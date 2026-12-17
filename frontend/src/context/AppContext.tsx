/** Global app state: auth token, backend health, safety controls and toasts. */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { ApiError, UNAUTHORIZED_EVENT, api, getToken, setToken } from "../api/client";
import type { Controls, Health } from "../api/types";
import { useResource } from "../hooks/useResource";

export type ToastTone = "info" | "success" | "error";

export interface Toast {
  id: number;
  message: string;
  tone: ToastTone;
}

interface AppContextValue {
  token: string | null;
  updateToken: (token: string | null) => void;
  authOpen: boolean;
  setAuthOpen: (open: boolean) => void;
  health: Health | null;
  healthError: ApiError | null;
  connected: boolean;
  refreshHealth: () => void;
  controls: Controls | null;
  refreshControls: () => void;
  emergencyStop: (engaged: boolean, reason?: string) => Promise<void>;
  toasts: Toast[];
  toast: (message: string, tone?: ToastTone) => void;
  dismissToast: (id: number) => void;
}

const AppContext = createContext<AppContextValue | null>(null);

export function AppProvider({ children }: { children: ReactNode }) {
  const [token, setTokenState] = useState<string | null>(() => getToken());
  const [authOpen, setAuthOpen] = useState(false);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const toastId = useRef(0);

  const dismissToast = useCallback((id: number) => {
    setToasts((current) => current.filter((toast) => toast.id !== id));
  }, []);

  const toast = useCallback(
    (message: string, tone: ToastTone = "info") => {
      const id = ++toastId.current;
      setToasts((current) => [...current, { id, message, tone }]);
      window.setTimeout(() => dismissToast(id), 5200);
    },
    [dismissToast],
  );

  const updateToken = useCallback(
    (next: string | null) => {
      setToken(next);
      setTokenState(next);
      if (next) setAuthOpen(false);
    },
    [],
  );

  const health = useResource((signal) => api.health(signal), "health", { intervalMs: 6000 });
  const controls = useResource((signal) => api.controls(signal), "controls", {
    intervalMs: 6000,
  });

  useEffect(() => {
    const onUnauthorized = () => setAuthOpen(true);
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, []);

  const emergencyStop = useCallback(
    async (engaged: boolean, reason = "") => {
      try {
        await api.setEmergencyStop({ engaged, reason });
        toast(engaged ? "Emergency stop engaged" : "Emergency stop cleared", engaged ? "error" : "success");
      } catch (error) {
        toast(error instanceof Error ? error.message : "Failed to update controls", "error");
      } finally {
        controls.refresh();
        health.refresh();
      }
    },
    [controls, health, toast],
  );

  const value = useMemo<AppContextValue>(
    () => ({
      token,
      updateToken,
      authOpen,
      setAuthOpen,
      health: health.data,
      healthError: health.error,
      connected: health.data !== null && health.error === null,
      refreshHealth: health.refresh,
      controls: controls.data,
      refreshControls: controls.refresh,
      emergencyStop,
      toasts,
      toast,
      dismissToast,
    }),
    [
      token,
      updateToken,
      authOpen,
      health.data,
      health.error,
      health.refresh,
      controls.data,
      controls.refresh,
      emergencyStop,
      toasts,
      toast,
      dismissToast,
    ],
  );

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp(): AppContextValue {
  const context = useContext(AppContext);
  if (!context) throw new Error("useApp must be used inside AppProvider");
  return context;
}
