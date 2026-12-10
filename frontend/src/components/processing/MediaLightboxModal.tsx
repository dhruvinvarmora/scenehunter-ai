"use client";

import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Download, Eye, EyeOff, X } from "lucide-react";
import { mediaUrl } from "@/lib/api";

export interface LightboxItem {
  url: string;
  filename: string;
  timestampHms: string;
  confidence?: number;
  bbox?: number[];
  videoWidth?: number;
  videoHeight?: number;
}

interface Props {
  items: LightboxItem[];
  index: number;
  onClose: () => void;
  onChangeIndex: (newIndex: number) => void;
}

export function MediaLightboxModal({
  items,
  index,
  onClose,
  onChangeIndex,
}: Props) {
  const [showBox, setShowBox] = useState(true);
  const current = items[index];

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
      } else if (e.key === "ArrowLeft" && index > 0) {
        onChangeIndex(index - 1);
      } else if (e.key === "ArrowRight" && index < items.length - 1) {
        onChangeIndex(index + 1);
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [index, items.length, onClose, onChangeIndex]);

  if (!current) return null;

  const hasBox =
    showBox &&
    current.bbox &&
    current.bbox.length === 4 &&
    current.videoWidth &&
    current.videoHeight;

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/85 backdrop-blur-sm p-4"
      onClick={onClose}
    >
      <div
        className="relative max-w-5xl w-full rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-3">
            <span className="font-mono tabular-nums text-[var(--primary)] font-semibold">
              {current.timestampHms}
            </span>
            {current.confidence !== undefined && (
              <span className="rounded bg-[var(--success)]/15 px-2 py-0.5 text-[var(--success)] font-mono tabular-nums">
                {(current.confidence * 100).toFixed(1)}%
              </span>
            )}
            <span className="text-[var(--text-secondary)] truncate max-w-xs">{current.filename}</span>
          </div>

          <div className="flex items-center gap-2">
            {current.bbox && current.bbox.length === 4 && (
              <button
                type="button"
                onClick={() => setShowBox((v) => !v)}
                className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-2.5 text-xs text-[var(--text)] hover:bg-[var(--elevated)]"
              >
                {showBox ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                {showBox ? "Hide Face Box" : "Show Face Box"}
              </button>
            )}
            <a
              href={mediaUrl(current.url)}
              download={current.filename}
              target="_blank"
              rel="noreferrer"
              className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--primary)] px-2.5 text-xs font-semibold text-white hover:brightness-110"
            >
              <Download className="h-3.5 w-3.5" />
              Download
            </a>
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-[var(--border)] p-1 text-[var(--text-secondary)] hover:bg-[var(--elevated)] hover:text-[var(--text)]"
              aria-label="Close lightbox"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="relative flex items-center justify-center bg-black rounded-xl overflow-hidden max-h-[75vh]">
          <img
            src={mediaUrl(current.url)}
            alt={current.filename}
            className="max-h-[75vh] w-auto object-contain"
          />
          {hasBox && current.bbox && current.videoWidth && current.videoHeight && (
            <svg
              viewBox={`0 0 ${current.videoWidth} ${current.videoHeight}`}
              className="pointer-events-none absolute inset-0 h-full w-full"
              preserveAspectRatio="xMidYMid meet"
            >
              <rect
                x={current.bbox[0]}
                y={current.bbox[1]}
                width={Math.max(1, current.bbox[2] - current.bbox[0])}
                height={Math.max(1, current.bbox[3] - current.bbox[1])}
                fill="none"
                stroke="#38bdf8"
                strokeWidth={Math.max(2, current.videoWidth / 320)}
              />
            </svg>
          )}

          {index > 0 && (
            <button
              type="button"
              onClick={() => onChangeIndex(index - 1)}
              className="absolute left-3 rounded-full bg-black/70 p-2 text-white hover:bg-black"
              aria-label="Previous image"
            >
              <ChevronLeft className="h-5 w-5" />
            </button>
          )}
          {index < items.length - 1 && (
            <button
              type="button"
              onClick={() => onChangeIndex(index + 1)}
              className="absolute right-3 rounded-full bg-black/70 p-2 text-white hover:bg-black"
              aria-label="Next image"
            >
              <ChevronRight className="h-5 w-5" />
            </button>
          )}
        </div>

        <div className="text-center text-[11px] text-slate-400">
          {index + 1} / {items.length} &bull; Use &larr; / &rarr; to navigate, Esc to close
        </div>
      </div>
    </div>
  );
}
