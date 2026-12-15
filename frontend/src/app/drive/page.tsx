"use client";

import { useEffect, useState } from "react";
import {
  CheckCircle2,
  Cloud,
  CloudOff,
  FolderOpen,
  HardDrive,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  UploadCloud,
} from "lucide-react";
import { apiFetch, DriveStatus, SystemInfo } from "@/lib/api";
import { useLiveStudio } from "@/components/LiveStudioContext";
import {
  Button,
  ConfirmationDialog,
  EmptyState,
  PageHeader,
  StatCard,
  StatusBadge,
  useToast,
} from "@/components/ui";

function fmtSize(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${bytes} B`;
}

export default function DriveColabCenterPage() {
  const { activeProject } = useLiveStudio();
  const { pushToast } = useToast();
  const [drive, setDrive] = useState<DriveStatus | null>(null);
  const [sysInfo, setSysInfo] = useState<SystemInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [oauthBanner, setOauthBanner] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);
  const [destInput, setDestInput] = useState("SceneHunter AI");
  const [editingDest, setEditingDest] = useState(false);

  async function load() {
    setLoading(true);
    try {
      const [d, s] = await Promise.all([
        apiFetch<DriveStatus>("/api/drive/status"),
        apiFetch<SystemInfo>("/api/system/info"),
      ]);
      setDrive(d);
      if (d.destination_folder) setDestInput(d.destination_folder);
      setSysInfo(s);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get("connected") === "1") {
      setOauthBanner({
        kind: "success",
        text: "Google Drive connected successfully. Project folders and progress have been synchronized.",
      });
    } else if (params.get("oauth_error")) {
      setOauthBanner({
        kind: "error",
        text: `Google sign-in did not complete: ${params.get("oauth_error")}`,
      });
    }
    load().catch(() => {});
  }, []);

  async function handleSignInGoogle() {
    setBusyAction("signin");
    try {
      const res = await apiFetch<{ auth_url: string }>(
        "/api/drive/oauth/start?return_to=/drive"
      );
      window.location.href = res.auth_url;
    } catch (err: unknown) {
      pushToast({
        kind: "error",
        title: "Google Drive sign-in unavailable",
        description: err instanceof Error ? err.message : "Failed to start Google sign-in",
      });
      setBusyAction(null);
    }
  }

  async function handleTestConnection() {
    setBusyAction("test");
    try {
      const res = await apiFetch<DriveStatus>("/api/drive/test", { method: "POST" });
      setDrive((prev) => (prev ? { ...prev, ...res } : res));
      pushToast({
        kind: res.connection_verified ? "success" : "warning",
        title: res.connection_verified ? "Connection verified" : "Verification warning",
        description: res.startup_message,
      });
    } catch (err: unknown) {
      pushToast({
        kind: "error",
        title: "Connection test failed",
        description: err instanceof Error ? err.message : "Request failed",
      });
    } finally {
      setBusyAction(null);
    }
  }

  async function handleSyncNow() {
    setBusyAction("sync");
    try {
      const res = await apiFetch<DriveStatus>(
        `/api/drive/sync?project_name=${encodeURIComponent(activeProject)}`,
        { method: "POST" }
      );
      setDrive((prev) => (prev ? { ...prev, ...res } : res));
      pushToast({
        kind: "success",
        title: "Synchronization complete",
        description: res.startup_message,
      });
    } catch (err: unknown) {
      pushToast({
        kind: "error",
        title: "Sync failed",
        description: err instanceof Error ? err.message : "Failed to synchronize",
      });
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRetryUploads() {
    setBusyAction("retry");
    try {
      const res = await apiFetch<DriveStatus>("/api/drive/uploads/retry", {
        method: "POST",
      });
      setDrive((prev) => (prev ? { ...prev, ...res } : res));
      pushToast({
        kind: "success",
        title: "Upload queue retried",
        description: "Pending and failed uploads were processed.",
      });
    } catch (err: unknown) {
      pushToast({
        kind: "error",
        title: "Retry failed",
        description: err instanceof Error ? err.message : "Retry failed",
      });
    } finally {
      setBusyAction(null);
    }
  }

  async function handleSaveDestination(e: React.FormEvent) {
    e.preventDefault();
    setBusyAction("dest");
    try {
      const res = await apiFetch<DriveStatus>("/api/drive/config", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ destination_folder: destInput.trim() || "SceneHunter AI" }),
      });
      setDrive((prev) => (prev ? { ...prev, ...res } : res));
      setEditingDest(false);
      pushToast({
        kind: "success",
        title: "Destination folder updated",
        description: `Uploads will now organize under ${res.destination_folder || destInput}.`,
      });
    } catch (err: unknown) {
      pushToast({
        kind: "error",
        title: "Failed updating folder",
        description: err instanceof Error ? err.message : "Error",
      });
    } finally {
      setBusyAction(null);
    }
  }

  async function handleToggleUploadQueue() {
    const endpoint = drive?.uploads_paused
      ? "/api/drive/uploads/resume"
      : "/api/drive/uploads/pause";
    setBusyAction("queue-toggle");
    try {
      const res = await apiFetch<DriveStatus>(endpoint, { method: "POST" });
      setDrive((prev) => (prev ? { ...prev, ...res } : res));
      pushToast({
        kind: "info",
        title: res.uploads_paused ? "Upload queue paused" : "Upload queue resumed",
        description: res.uploads_paused
          ? "Local episode processing continues independently."
          : "Background Drive uploads resumed.",
      });
    } finally {
      setBusyAction(null);
    }
  }

  async function handleDisconnect() {
    setConfirmDisconnect(false);
    setBusyAction("disconnect");
    try {
      const res = await apiFetch<DriveStatus>("/api/drive/disconnect", {
        method: "POST",
      });
      setDrive((prev) => (prev ? { ...prev, ...res } : res));
      pushToast({
        kind: "info",
        title: "Google Drive disconnected",
        description: "Your existing files in Google Drive were kept intact.",
      });
    } finally {
      setBusyAction(null);
    }
  }

  const isConnected = Boolean(drive?.connected);
  const totalCompleted =
    drive?.checkpoints.reduce((acc, c) => acc + c.completed_count, 0) ?? 0;
  const uploads = drive?.uploads;

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumb="System / Cloud Storage"
        title="Google Drive & Colab"
        subtitle="Connect your Google account once to store extracted clips, screenshots, and recoverable project progress."
        badge={
          <StatusBadge
            status={isConnected ? (drive?.connection_verified ? "linked" : "warning") : "offline"}
            size="md"
          />
        }
        actions={
          <Button variant="secondary" onClick={load} loading={loading} icon={<RefreshCw className="h-3.5 w-3.5" />}>
            Refresh
          </Button>
        }
      />

      {oauthBanner && (
        <div
          className={`rounded-xl border px-4 py-3 text-xs ${
            oauthBanner.kind === "success"
              ? "border-[var(--success)]/35 bg-[var(--soft-accent)] text-[var(--primary-deep)]"
              : "border-[var(--error)]/35 bg-[var(--error)]/10 text-[var(--error)]"
          }`}
        >
          {oauthBanner.text}
        </div>
      )}

      {/* Simple One-Click Google Sign-In Card when NOT connected */}
      {!isConnected && (
        <section className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-8 text-center space-y-4">
          <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl border border-[var(--border)] bg-[var(--soft-accent)] text-[var(--primary-deep)]">
            <Cloud className="h-7 w-7" />
          </div>
          <div className="mx-auto max-w-md space-y-1.5">
            <h2 className="text-lg font-semibold text-[var(--text)]">
              Connect your Google Drive
            </h2>
            <p className="text-[13px] text-[var(--text-secondary)]">
              Google Drive will store extracted clips, screenshots, and project progress
              so you can safely resume after restarts. Original episode videos stay local.
            </p>
          </div>

          {drive && drive.oauth_configured === false ? (
            <div className="mx-auto max-w-md rounded-xl border border-[var(--warning)]/35 bg-[var(--warning)]/10 p-3 text-xs text-[var(--text)]">
              Google Drive sign-in is not configured in this application build. Contact your
              administrator to enable Google sign-in.
            </div>
          ) : (
            <div className="pt-1">
              <Button
                variant="primary"
                size="lg"
                onClick={handleSignInGoogle}
                loading={busyAction === "signin"}
                icon={<ShieldCheck className="h-4 w-4" />}
              >
                Sign in with Google
              </Button>
            </div>
          )}
        </section>
      )}

      {/* Connected Account & Actions */}
      {isConnected && drive && (
        <section className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-[var(--border)] bg-[var(--soft-accent)] text-[var(--primary-deep)]">
                <CheckCircle2 className="h-5 w-5" />
              </div>
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold text-[var(--text)]">
                    {drive.account_email || "Connected Google Account"}
                  </span>
                  <StatusBadge
                    status={drive.connection_verified ? "active" : "warning"}
                  />
                </div>
                <div className="text-xs text-[var(--text-secondary)]">
                  Destination: <strong className="text-[var(--text)]">{drive.destination_folder || "SceneHunter AI"}</strong>
                  {drive.last_sync_at
                    ? ` • Last sync: ${new Date(drive.last_sync_at).toLocaleString()}`
                    : ""}
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="secondary"
                onClick={() => setEditingDest((v) => !v)}
              >
                Change Folder
              </Button>
              <Button
                variant="secondary"
                onClick={handleToggleUploadQueue}
                loading={busyAction === "queue-toggle"}
                icon={
                  drive.uploads_paused ? (
                    <Play className="h-3.5 w-3.5" />
                  ) : (
                    <Pause className="h-3.5 w-3.5" />
                  )
                }
              >
                {drive.uploads_paused ? "Resume Uploads" : "Pause Uploads"}
              </Button>
              <Button
                variant="secondary"
                onClick={handleTestConnection}
                loading={busyAction === "test"}
              >
                Test Connection
              </Button>
              <Button
                variant="primary"
                onClick={handleSyncNow}
                loading={busyAction === "sync"}
                icon={<UploadCloud className="h-3.5 w-3.5" />}
              >
                Synchronize Now
              </Button>
              <Button
                variant="ghost"
                onClick={handleSignInGoogle}
                loading={busyAction === "signin"}
              >
                Reconnect
              </Button>
              <Button
                variant="danger"
                onClick={() => setConfirmDisconnect(true)}
                loading={busyAction === "disconnect"}
                icon={<CloudOff className="h-3.5 w-3.5" />}
              >
                Disconnect
              </Button>
            </div>
          </div>

          {editingDest && (
            <form
              onSubmit={handleSaveDestination}
              className="flex flex-wrap items-center gap-2 border-t border-[var(--border)] pt-3 text-xs"
            >
              <label className="text-[var(--text-secondary)]">Destination Folder Name:</label>
              <input
                value={destInput}
                onChange={(e) => setDestInput(e.target.value)}
                placeholder="e.g. TMKOC_Extracted"
                className="h-8 w-64 rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3 text-xs text-[var(--text)]"
              />
              <Button type="submit" variant="primary" size="sm" loading={busyAction === "dest"}>
                Save Folder
              </Button>
              <Button type="button" variant="ghost" size="sm" onClick={() => setEditingDest(false)}>
                Cancel
              </Button>
            </form>
          )}
        </section>
      )}

      {/* Live Upload Activity Banner */}
      {drive?.active_upload && (
        <section className="rounded-2xl border border-[var(--primary)]/35 bg-[var(--soft-accent)] p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-3">
            <UploadCloud className="h-4 w-4 text-[var(--primary-deep)] animate-pulse" />
            <div>
              <div className="font-semibold text-[var(--text)]">
                Uploading {drive.active_upload.filename}
              </div>
              <div className="text-[var(--text-secondary)]">
                {drive.active_upload.character_slug} &bull; Ep {drive.active_upload.episode_number} &bull;{" "}
                {fmtSize(drive.active_upload.file_size_bytes)}
                {drive.active_upload.retry_count > 0
                  ? ` • Retry #${drive.active_upload.retry_count}`
                  : ""}
              </div>
            </div>
          </div>
          <StatusBadge status="processing" />
        </section>
      )}

      {/* KPI Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Uploaded Clips"
          value={uploads?.total_clips_uploaded ?? 0}
          sublabel={`${uploads?.completed ?? 0} verified files`}
          icon={<UploadCloud className="h-4 w-4" />}
          tone="success"
        />
        <StatCard
          label="Uploaded Screenshots"
          value={uploads?.total_screenshots_uploaded ?? 0}
          sublabel={`${uploads?.pending ?? 0} pending • ${uploads?.failed ?? 0} failed`}
          icon={<FolderOpen className="h-4 w-4" />}
          tone="primary"
        />
        <StatCard
          label="Completed Episodes"
          value={drive?.reconciliation?.completed_count ?? totalCompleted}
          sublabel={
            drive?.reconciliation?.next_pending_episode
              ? `Next pending: Ep ${drive.reconciliation.next_pending_episode}`
              : undefined
          }
          tone="default"
        />
        <StatCard
          label="Uploaded Storage"
          value={fmtSize(uploads?.total_uploaded_bytes ?? 0)}
          sublabel={`${uploads?.completed ?? 0} verified files • ${
            sysInfo ? `${(sysInfo.storage.free_bytes / 1024 ** 3).toFixed(0)} GB local free` : ""
          }`}
          icon={<HardDrive className="h-4 w-4" />}
        />
      </div>

      {/* Upload Activity Queue */}
      {uploads && uploads.items.length > 0 && (
        <section className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-[var(--text)]">
              Upload Activity ({uploads.items.length})
            </h2>
            {uploads.failed > 0 && (
              <Button
                variant="secondary"
                size="sm"
                onClick={handleRetryUploads}
                loading={busyAction === "retry"}
                icon={<RotateCcw className="h-3.5 w-3.5" />}
              >
                Retry Failed ({uploads.failed})
              </Button>
            )}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[var(--border)] text-[var(--muted)]">
                <tr>
                  <th className="py-2 pr-3 font-medium">File</th>
                  <th className="py-2 pr-3 font-medium">Character</th>
                  <th className="py-2 pr-3 font-medium">Episode</th>
                  <th className="py-2 pr-3 font-medium">Size</th>
                  <th className="py-2 font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]/60">
                {uploads.items.map((u) => (
                  <tr key={u.id}>
                    <td className="py-2 pr-3 font-mono text-[var(--text)]">{u.filename}</td>
                    <td className="py-2 pr-3 text-[var(--text-secondary)]">{u.character_slug}</td>
                    <td className="py-2 pr-3 font-mono tabular-nums">Ep {u.episode_number}</td>
                    <td className="py-2 pr-3 font-mono tabular-nums text-[var(--text-secondary)]">
                      {fmtSize(u.file_size_bytes)}
                    </td>
                    <td className="py-2">
                      <StatusBadge status={u.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Checkpoints */}
      <section className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-3">
        <h2 className="text-sm font-semibold text-[var(--text)]">
          Colab &amp; Local Episode Checkpoints
        </h2>
        {!drive || drive.checkpoints.length === 0 ? (
          <EmptyState
            icon={<Cloud className="h-5 w-5" />}
            title="No Checkpoints Yet"
            description="Episode progress checkpoints will appear here once processing runs."
          />
        ) : (
          <div className="grid sm:grid-cols-2 gap-3">
            {drive.checkpoints.map((cp) => (
              <div
                key={cp.file}
                className="rounded-xl border border-[var(--border)] bg-[var(--surface-2)] p-4 flex items-center justify-between gap-3 text-xs"
              >
                <div className="min-w-0">
                  <div className="font-semibold text-[var(--text)] truncate">
                    {cp.show_name}
                  </div>
                  <div className="text-[var(--text-secondary)] truncate">
                    {cp.character_slug} &bull; {cp.completed_count} completed &bull;{" "}
                    {cp.failed_count} failed
                  </div>
                </div>
                <div className="text-right font-mono tabular-nums shrink-0">
                  <div className="text-[var(--success)] font-semibold">
                    Last: Ep {cp.last_completed_episode ?? 0}
                  </div>
                  <div className="text-[var(--primary-deep)]">
                    Next: Ep {cp.next_pending_episode ?? 1}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <ConfirmationDialog
        open={confirmDisconnect}
        title="Disconnect Google Drive?"
        message="This will remove the saved Google account connection from this computer. Your folders, clips, screenshots, and progress manifests in Google Drive will NOT be deleted."
        confirmLabel="Disconnect"
        danger
        onCancel={() => setConfirmDisconnect(false)}
        onConfirm={handleDisconnect}
      />
    </div>
  );
}
