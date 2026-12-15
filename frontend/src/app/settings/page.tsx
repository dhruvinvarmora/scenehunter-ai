"use client";

import { useEffect, useState } from "react";
import { apiFetch, DriveStatus } from "@/lib/api";
import { useTheme } from "@/components/ThemeProvider";
import { useLiveStudio } from "@/components/LiveStudioContext";
import { PageHeader, StatusBadge } from "@/components/ui";

interface SettingsState {
  database_url: string;
  library_dir: string;
  similarity_threshold: number;
  frame_accurate_clips: boolean;
  save_all_frames: boolean;
  youtube_api_key: string;
  meta_page_id: string;
  meta_ig_user_id: string;
  meta_page_access_token: string;
}

type Category =
  | "general"
  | "appearance"
  | "ai"
  | "processing"
  | "media"
  | "storage"
  | "integrations"
  | "advanced";

const CATEGORIES: Array<{ key: Category; label: string }> = [
  { key: "general", label: "General" },
  { key: "appearance", label: "Appearance" },
  { key: "ai", label: "AI Recognition" },
  { key: "processing", label: "Processing" },
  { key: "media", label: "Media" },
  { key: "storage", label: "Storage" },
  { key: "integrations", label: "Integrations" },
  { key: "advanced", label: "Advanced" },
];

export default function SettingsPage() {
  const { theme, setTheme, density, setDensity } = useTheme();
  const { activeProject, setActiveProject } = useLiveStudio();
  const [category, setCategory] = useState<Category>("general");
  const [form, setForm] = useState<SettingsState | null>(null);
  const [driveStatus, setDriveStatus] = useState<DriveStatus | null>(null);
  const [msg, setMsg] = useState("");

  useEffect(() => {
    apiFetch<SettingsState>("/api/settings").then(setForm).catch(() => {});
    apiFetch<DriveStatus>("/api/drive/status").then(setDriveStatus).catch(() => {});
  }, []);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!form) return;
    setMsg("Saving...");
    try {
      const updated = await apiFetch<SettingsState>("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          similarity_threshold: Number(form.similarity_threshold),
          frame_accurate_clips: form.frame_accurate_clips,
          save_all_frames: form.save_all_frames,
          youtube_api_key: form.youtube_api_key,
          meta_page_id: form.meta_page_id,
          meta_ig_user_id: form.meta_ig_user_id,
          meta_page_access_token: form.meta_page_access_token,
        }),
      });
      setForm(updated);
      setMsg("Settings saved successfully.");
    } catch (err: unknown) {
      setMsg(`Error: ${err instanceof Error ? err.message : "Failed"}`);
    }
  }

  if (!form) {
    return <div className="p-6 text-sm text-[var(--muted)]">Loading settings...</div>;
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Settings"
        subtitle="Configure theme, AI sensitivity, media extraction, storage paths, Google Drive, YouTube, and Meta integrations."
      />

      <div className="grid md:grid-cols-4 gap-6 items-start">
        {/* Category Nav */}
        <nav className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-2 space-y-1">
          {CATEGORIES.map((c) => (
            <button
              key={c.key}
              type="button"
              onClick={() => setCategory(c.key)}
              className={`w-full text-left rounded-lg px-3 py-2 text-xs font-medium transition ${
                category === c.key
                  ? "bg-[var(--primary)]/15 text-[var(--primary)]"
                  : "text-[var(--muted)] hover:bg-[var(--elevated)] hover:text-[var(--text)]"
              }`}
            >
              {c.label}
            </button>
          ))}
        </nav>

        {/* Category Content */}
        <form
          onSubmit={handleSave}
          className="md:col-span-3 rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-5 text-xs"
        >
          {category === "general" && (
            <div className="space-y-4">
              <h2 className="text-sm font-semibold text-[var(--text)]">General Preferences</h2>
              <div>
                <label className="block text-[var(--muted)] mb-1">Default Show / Project</label>
                <input
                  value={activeProject}
                  onChange={(e) => setActiveProject(e.target.value)}
                  className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3"
                />
              </div>
            </div>
          )}

          {category === "appearance" && (
            <div className="space-y-4">
              <h2 className="text-sm font-semibold text-[var(--text)]">Appearance</h2>
              <div className="grid sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-[var(--muted)] mb-1.5">Theme</label>
                  <div className="flex gap-2">
                    {(["dark", "light"] as const).map((t) => (
                      <button
                        key={t}
                        type="button"
                        onClick={() => setTheme(t)}
                        className={`flex-1 h-9 rounded-lg border font-medium capitalize ${
                          theme === t
                            ? "border-[var(--primary)] bg-[var(--primary)]/15 text-[var(--primary)]"
                            : "border-[var(--border)] bg-[var(--bg)] text-[var(--muted)]"
                        }`}
                      >
                        {t}
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <label className="block text-[var(--muted)] mb-1.5">Layout Density</label>
                  <div className="flex gap-2">
                    {(["comfortable", "compact"] as const).map((d) => (
                      <button
                        key={d}
                        type="button"
                        onClick={() => setDensity(d)}
                        className={`flex-1 h-9 rounded-lg border font-medium capitalize ${
                          density === d
                            ? "border-[var(--primary)] bg-[var(--primary)]/15 text-[var(--primary)]"
                            : "border-[var(--border)] bg-[var(--bg)] text-[var(--muted)]"
                        }`}
                      >
                        {d}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          )}

          {category === "ai" && (
            <div className="space-y-4">
              <h2 className="text-sm font-semibold text-[var(--text)]">AI Recognition</h2>
              <div>
                <label className="block text-[var(--muted)] mb-1">
                  Face Similarity Threshold (0.30 &ndash; 0.70)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min={0.2}
                  max={0.9}
                  value={form.similarity_threshold}
                  onChange={(e) =>
                    setForm({ ...form, similarity_threshold: Number(e.target.value) })
                  }
                  className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3"
                />
              </div>
            </div>
          )}

          {category === "processing" && (
            <div className="space-y-3">
              <h2 className="text-sm font-semibold text-[var(--text)]">Processing &amp; Queue</h2>
              <p className="text-[var(--muted)]">
                Sequential queue workers support episode-boundary pause/resume and automatic source cleanup.
              </p>
            </div>
          )}

          {category === "media" && (
            <div className="space-y-4">
              <h2 className="text-sm font-semibold text-[var(--text)]">
                Clip &amp; Screenshot Extraction
              </h2>
              <label className="flex items-center gap-2 text-[var(--text)]">
                <input
                  type="checkbox"
                  checked={form.frame_accurate_clips}
                  onChange={(e) =>
                    setForm({ ...form, frame_accurate_clips: e.target.checked })
                  }
                />
                Frame-accurate 1s clips (FFmpeg re-encode with +faststart)
              </label>
              <label className="flex items-center gap-2 text-[var(--text)]">
                <input
                  type="checkbox"
                  checked={form.save_all_frames}
                  onChange={(e) =>
                    setForm({ ...form, save_all_frames: e.target.checked })
                  }
                />
                Save all matching frames per second (Full Coverage)
              </label>
            </div>
          )}

          {category === "storage" && (
            <div className="space-y-4">
              <h2 className="text-sm font-semibold text-[var(--text)]">Storage Paths</h2>
              <div>
                <label className="block text-[var(--muted)] mb-1">Library Directory</label>
                <input
                  value={form.library_dir}
                  disabled
                  className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3 text-[var(--muted)]"
                />
              </div>
              {driveStatus && (
                <div className="rounded-xl border border-[var(--border)] bg-[var(--bg)] p-3 space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-[var(--text)]">Shared Drive Root</span>
                    <StatusBadge status={driveStatus.is_shared_drive ? "linked" : "local"} />
                  </div>
                  <code className="text-[var(--primary)]">{driveStatus.shared_root}</code>
                </div>
              )}
            </div>
          )}

          {category === "integrations" && (
            <div className="space-y-6">
              <div className="rounded-xl border border-[var(--border)] bg-[var(--surface-2)] p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-sm font-semibold text-[var(--text)]">Google Drive</h2>
                    <p className="text-xs text-[var(--text-secondary)]">
                      {driveStatus?.connected
                        ? `Connected as ${driveStatus.account_email || "Google Account"}`
                        : "Connect your Google Drive to store extracted clips, screenshots, and project progress."}
                    </p>
                  </div>
                  <StatusBadge
                    status={driveStatus?.connected ? "linked" : "offline"}
                  />
                </div>
                <div className="flex flex-wrap gap-2">
                  {!driveStatus?.connected ? (
                    <button
                      type="button"
                      disabled={driveStatus?.oauth_configured === false}
                      onClick={async () => {
                        try {
                          const res = await apiFetch<{ auth_url: string }>(
                            "/api/drive/oauth/start?return_to=/settings"
                          );
                          window.location.href = res.auth_url;
                        } catch (err: unknown) {
                          setMsg(
                            err instanceof Error
                              ? err.message
                              : "Google Drive sign-in is not configured in this build."
                          );
                        }
                      }}
                      className="h-8 rounded-lg bg-[var(--primary-deep)] px-3.5 text-xs font-semibold text-white hover:bg-[var(--primary)] disabled:opacity-50"
                    >
                      Connect Google Drive
                    </button>
                  ) : (
                    <>
                      <button
                        type="button"
                        onClick={async () => {
                          const res = await apiFetch<DriveStatus>("/api/drive/test", {
                            method: "POST",
                          });
                          setDriveStatus((p) => (p ? { ...p, ...res } : res));
                          setMsg(res.startup_message || "Drive connection verified.");
                        }}
                        className="h-8 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 text-xs font-medium text-[var(--text)] hover:bg-[var(--elevated)]"
                      >
                        Test Connection
                      </button>
                      <button
                        type="button"
                        onClick={async () => {
                          const res = await apiFetch<DriveStatus>("/api/drive/disconnect", {
                            method: "POST",
                          });
                          setDriveStatus((p) => (p ? { ...p, ...res } : res));
                          setMsg("Google Drive disconnected. Cloud files were preserved.");
                        }}
                        className="h-8 rounded-lg border border-[var(--error)]/30 bg-[var(--error)]/10 px-3 text-xs font-medium text-[var(--error)]"
                      >
                        Disconnect
                      </button>
                    </>
                  )}
                </div>
              </div>

              <h2 className="text-sm font-semibold text-[var(--text)]">
                YouTube &amp; Meta Integrations
              </h2>
              <div>
                <label className="block text-[var(--muted)] mb-1">YOUTUBE_API_KEY</label>
                <input
                  type="password"
                  value={form.youtube_api_key}
                  onChange={(e) => setForm({ ...form, youtube_api_key: e.target.value })}
                  placeholder="AIza..."
                  className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3"
                />
              </div>
              <div className="grid sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-[var(--muted)] mb-1">Facebook Page ID</label>
                  <input
                    value={form.meta_page_id}
                    onChange={(e) => setForm({ ...form, meta_page_id: e.target.value })}
                    className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3"
                  />
                </div>
                <div>
                  <label className="block text-[var(--muted)] mb-1">Instagram User ID</label>
                  <input
                    value={form.meta_ig_user_id}
                    onChange={(e) => setForm({ ...form, meta_ig_user_id: e.target.value })}
                    className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3"
                  />
                </div>
              </div>
              <div>
                <label className="block text-[var(--muted)] mb-1">Meta Page Access Token</label>
                <input
                  type="password"
                  value={form.meta_page_access_token}
                  onChange={(e) =>
                    setForm({ ...form, meta_page_access_token: e.target.value })
                  }
                  className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3"
                />
              </div>
            </div>
          )}

          {category === "advanced" && (
            <div className="space-y-4">
              <h2 className="text-sm font-semibold text-[var(--text)]">Database &amp; Diagnostics</h2>
              <div>
                <label className="block text-[var(--muted)] mb-1">Database URL (Read-only)</label>
                <input
                  value={form.database_url}
                  disabled
                  className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3 text-[var(--muted)]"
                />
              </div>
            </div>
          )}

          <div className="flex items-center justify-between pt-3 border-t border-[var(--border)]">
            <span className="text-[var(--primary)]">{msg}</span>
            <button
              type="submit"
              className="h-9 rounded-lg bg-[var(--primary)] px-4 font-semibold text-white hover:opacity-90"
            >
              Save Settings
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
