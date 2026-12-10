"use client";

import { createContext, useContext, useEffect, useRef, useState } from "react";
import {
  API_BASE,
  apiFetch,
  Character,
  DriveStatus,
  LiveProcessingSnapshot,
} from "@/lib/api";

export interface StudioNotification {
  id: string;
  level: "info" | "success" | "warning" | "error";
  title: string;
  message: string;
  timestamp: string;
  read: boolean;
}

interface LiveStudioContextValue {
  snapshot: LiveProcessingSnapshot | null;
  wsConnected: boolean;
  backendOnline: boolean;
  characters: Character[];
  activeProject: string;
  setActiveProject: (show: string) => void;
  driveStatus: DriveStatus | null;
  notifications: StudioNotification[];
  unreadCount: number;
  markAllRead: () => void;
  pushNotification: (n: Omit<StudioNotification, "id" | "timestamp" | "read">, dedupKey?: string) => void;
  refreshGlobal: () => void;
}

const LiveStudioContext = createContext<LiveStudioContextValue>({
  snapshot: null,
  wsConnected: false,
  backendOnline: true,
  characters: [],
  activeProject: "Taarak Mehta Ka Ooltah Chashmah",
  setActiveProject: () => {},
  driveStatus: null,
  notifications: [],
  unreadCount: 0,
  markAllRead: () => {},
  pushNotification: () => {},
  refreshGlobal: () => {},
});

export function LiveStudioProvider({ children }: { children: React.ReactNode }) {
  const [snapshot, setSnapshot] = useState<LiveProcessingSnapshot | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [backendOnline, setBackendOnline] = useState(true);
  const [characters, setCharacters] = useState<Character[]>([]);
  const [activeProject, setActiveProject] = useState("Taarak Mehta Ka Ooltah Chashmah");
  const [driveStatus, setDriveStatus] = useState<DriveStatus | null>(null);
  const [notifications, setNotifications] = useState<StudioNotification[]>([]);

  const seenKeysRef = useRef<Set<string>>(new Set());
  const prevItemStatusRef = useRef<Map<number, string>>(new Map());
  const prevCheckpointRef = useRef<Map<string, number | null>>(new Map());

  function pushNotification(
    n: Omit<StudioNotification, "id" | "timestamp" | "read">,
    dedupKey?: string
  ) {
    if (dedupKey) {
      if (seenKeysRef.current.has(dedupKey)) return;
      seenKeysRef.current.add(dedupKey);
    }
    setNotifications((prev) => [
      {
        ...n,
        id: dedupKey || `${Date.now()}-${Math.random()}`,
        timestamp: new Date().toISOString(),
        read: false,
      },
      ...prev.slice(0, 29),
    ]);
  }

  function processSnapshotEvents(snap: LiveProcessingSnapshot) {
    for (const q of snap.queues || []) {
      for (const it of q.items || []) {
        const prev = prevItemStatusRef.current.get(it.id);
        if (prev && prev !== it.status) {
          if (it.status === "completed") {
            pushNotification(
              {
                level: "success",
                title: `Episode ${it.episode_number} Completed`,
                message: `${it.episode_title} — ${it.seconds_matched}s matched.`,
              },
              `item-done-${it.id}-${it.completed_at || ""}`
            );
          } else if (it.status === "failed") {
            pushNotification(
              {
                level: "error",
                title: `Episode ${it.episode_number} Failed`,
                message: it.error_message || "Processing failed.",
              },
              `item-fail-${it.id}-${it.completed_at || ""}`
            );
          }
        }
        prevItemStatusRef.current.set(it.id, it.status);
      }
    }
  }

  async function loadAll() {
    try {
      const [snap, chars, drv] = await Promise.all([
        apiFetch<LiveProcessingSnapshot>("/api/processing/live"),
        apiFetch<Character[]>("/api/characters"),
        apiFetch<DriveStatus>("/api/drive/status"),
      ]);
      setBackendOnline(true);
      setSnapshot(snap);
      processSnapshotEvents(snap);
      setCharacters(chars);
      setDriveStatus(drv);

      for (const cp of drv.checkpoints || []) {
        const prevEp = prevCheckpointRef.current.get(cp.file);
        if (
          prevEp !== undefined &&
          cp.last_completed_episode !== null &&
          cp.last_completed_episode !== prevEp
        ) {
          pushNotification(
            {
              level: "info",
              title: "Drive / Colab Checkpoint Updated",
              message: `${cp.show_name} reached Episode ${cp.last_completed_episode}.`,
            },
            `cp-${cp.file}-${cp.last_completed_episode}`
          );
        }
        prevCheckpointRef.current.set(cp.file, cp.last_completed_episode);
      }
    } catch {
      setBackendOnline(false);
    }
  }

  useEffect(() => {
    let ws: WebSocket | null = null;
    let pollTimer: ReturnType<typeof setInterval> | null = null;

    loadAll();

    try {
      const wsUrl = API_BASE.replace(/^http/, "ws") + "/ws/processing";
      ws = new WebSocket(wsUrl);
      ws.onopen = () => {
        setWsConnected(true);
        setBackendOnline(true);
      };
      ws.onmessage = (evt) => {
        try {
          const payload = JSON.parse(evt.data) as LiveProcessingSnapshot;
          setSnapshot(payload);
          setBackendOnline(true);
          processSnapshotEvents(payload);
        } catch {
          // ignore
        }
      };
      ws.onerror = () => setWsConnected(false);
      ws.onclose = () => {
        setWsConnected(false);
        pollTimer = setInterval(loadAll, 4000);
      };
    } catch {
      pollTimer = setInterval(loadAll, 4000);
    }

    const metaTimer = setInterval(() => {
      apiFetch<DriveStatus>("/api/drive/status").then(setDriveStatus).catch(() => {});
    }, 15000);

    return () => {
      if (ws) ws.close();
      if (pollTimer) clearInterval(pollTimer);
      clearInterval(metaTimer);
    };
  }, []);

  function markAllRead() {
    setNotifications((prev) => prev.map((n) => ({ ...n, read: true })));
  }

  const unreadCount = notifications.filter((n) => !n.read).length;

  return (
    <LiveStudioContext.Provider
      value={{
        snapshot,
        wsConnected,
        backendOnline,
        characters,
        activeProject,
        setActiveProject,
        driveStatus,
        notifications,
        unreadCount,
        markAllRead,
        pushNotification,
        refreshGlobal: loadAll,
      }}
    >
      {children}
    </LiveStudioContext.Provider>
  );
}

export function useLiveStudio() {
  return useContext(LiveStudioContext);
}
