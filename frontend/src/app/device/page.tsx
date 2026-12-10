"use client";

import { useEffect, useState } from "react";
import { Cpu, HardDrive, RefreshCw, Server, Zap } from "lucide-react";
import { apiFetch, SystemInfo } from "@/lib/api";
import { useLiveStudio } from "@/components/LiveStudioContext";
import { LoadingSkeleton, PageHeader, ProgressIndicator, StatCard, StatusBadge } from "@/components/ui";

function fmtGb(bytes: number): string {
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
}

function fmtMb(bytes: number): string {
  return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
}

export default function DevicePerformancePage() {
  const { snapshot } = useLiveStudio();
  const [info, setInfo] = useState<SystemInfo | null>(null);
  const [loading, setLoading] = useState(true);

  async function load() {
    setLoading(true);
    try {
      const data = await apiFetch<SystemInfo>("/api/system/info");
      setInfo(data);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const ramPct = info ? Math.round(info.ram.usage_pct) : 0;
  const diskPct =
    info && info.storage.total_bytes > 0
      ? Math.round((info.storage.used_bytes / info.storage.total_bytes) * 100)
      : 0;

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumb="System / Hardware & Telemetry"
        title="Device & Performance Center"
        subtitle="Real hardware telemetry, active ONNX execution provider, storage footprint, and workload recommendations."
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

      {!info && loading && <LoadingSkeleton rows={4} />}

      {info && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <StatCard
              label="CPU Threads"
              value={info.cpu.logical_cores}
              sublabel={info.cpu.model}
              icon={<Cpu className="h-4 w-4" />}
              tone="primary"
            />
            <StatCard
              label="Memory (RAM)"
              value={`${fmtGb(info.ram.used_bytes)} / ${fmtGb(info.ram.total_bytes)}`}
              sublabel={`${ramPct}% used • ${fmtGb(info.ram.available_bytes)} free`}
              icon={<Server className="h-4 w-4" />}
            />
            <StatCard
              label="AI Provider"
              value={info.gpu.available ? "CUDA GPU" : "CPU"}
              sublabel={info.gpu.model || info.gpu.active_provider}
              icon={<Zap className="h-4 w-4" />}
              tone={info.gpu.available ? "success" : "warning"}
            />
            <StatCard
              label="Avg Episode Time"
              value={
                snapshot?.avg_episode_sec
                  ? `${(snapshot.avg_episode_sec / 60).toFixed(1)} min`
                  : "—"
              }
              sublabel={`${fmtGb(info.storage.free_bytes)} free on disk`}
              icon={<HardDrive className="h-4 w-4" />}
            />
          </div>

          {/* Hardware & Storage Breakdown */}
          <div className="grid lg:grid-cols-2 gap-5">
            <section className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-4">
              <h2 className="text-sm font-semibold text-[var(--text)]">
                Detected Hardware &amp; Software
              </h2>
              <div className="space-y-3 text-xs">
                <ProgressIndicator
                  value={info.cpu.usage_pct ?? 0}
                  label={`CPU Load (${info.cpu.os} • ${info.cpu.architecture})`}
                />
                <ProgressIndicator value={ramPct} label="System RAM Usage" tone="warning" />
                <ProgressIndicator value={diskPct} label={`Disk Usage (${info.storage.root})`} />
              </div>

              <div className="grid grid-cols-2 gap-2 pt-2 border-t border-[var(--border)] text-xs">
                <div>
                  <span className="text-[var(--muted)]">Python:</span>{" "}
                  <span className="font-mono">{info.software.python_version}</span>
                </div>
                <div>
                  <span className="text-[var(--muted)]">ONNX Runtime:</span>{" "}
                  <span className="font-mono">{info.software.onnxruntime_version}</span>
                </div>
                <div>
                  <span className="text-[var(--muted)]">OpenCV:</span>{" "}
                  <span className="font-mono">{info.software.opencv_version}</span>
                </div>
                <div>
                  <span className="text-[var(--muted)]">FFmpeg:</span>{" "}
                  <span className="font-mono">
                    {info.software.ffmpeg_available ? "Available" : "Missing"}
                  </span>
                </div>
                <div className="col-span-2 truncate">
                  <span className="text-[var(--muted)]">Model:</span>{" "}
                  <span className="font-mono">{info.software.active_model}</span>
                </div>
                <div className="col-span-2 truncate">
                  <span className="text-[var(--muted)]">FFmpeg Build:</span>{" "}
                  <span className="font-mono text-[11px]">
                    {info.software.ffmpeg_version || "—"}
                  </span>
                </div>
              </div>
            </section>

            <section className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-4">
              <h2 className="text-sm font-semibold text-[var(--text)]">
                SceneHunter Storage Footprint
              </h2>
              <div className="space-y-2.5 text-xs">
                {[
                  { label: "Extracted Library (Clips & Screenshots)", val: fmtMb(info.storage.library_bytes) },
                  { label: "Downloaded Source Videos", val: fmtMb(info.storage.downloads_bytes) },
                  { label: "Compiled Reels & Videos", val: fmtMb(info.storage.compilations_bytes) },
                  { label: "Character Reference Portraits", val: fmtMb(info.storage.references_bytes) },
                ].map((row) => (
                  <div
                    key={row.label}
                    className="flex items-center justify-between rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3 py-2.5"
                  >
                    <span className="text-[var(--muted)]">{row.label}</span>
                    <span className="font-mono font-semibold text-[var(--text)]">{row.val}</span>
                  </div>
                ))}
              </div>

              <div className="pt-2 border-t border-[var(--border)] space-y-2">
                <div className="text-xs font-semibold text-[var(--text)]">
                  Hardware Recommendations
                </div>
                {info.recommendations.map((rec, i) => (
                  <div
                    key={i}
                    className="rounded-lg border border-[var(--border)] bg-[var(--bg)] p-3 text-xs space-y-1"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-[var(--text)]">{rec.category}</span>
                      <StatusBadge status={rec.level} />
                    </div>
                    <p className="text-[var(--muted)]">{rec.message}</p>
                  </div>
                ))}
              </div>
            </section>
          </div>
        </>
      )}
    </div>
  );
}
