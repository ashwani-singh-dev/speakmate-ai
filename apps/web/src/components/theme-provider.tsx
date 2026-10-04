"use client";

import { createContext, useContext, useEffect, useMemo, useSyncExternalStore, type ReactNode } from "react";

import {
  MOTION_STORAGE_KEY,
  THEME_STORAGE_KEY,
  applyMotion,
  applyTheme,
  readStored,
  systemPrefersDark,
  writeStored,
  type MotionPreference,
  type ThemePreference,
} from "@/lib/theme";

interface ThemeContextValue {
  theme: ThemePreference;
  resolvedTheme: "light" | "dark";
  setTheme: (theme: ThemePreference) => void;
  motion: MotionPreference;
  setMotion: (motion: MotionPreference) => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

/*
 * Stored preferences and the OS colour scheme are external state. Reading them through
 * useSyncExternalStore (with a server snapshot) keeps hydration consistent: the first
 * client render matches the server HTML, then React switches to the stored value. The
 * inline <head> script has already applied the right theme to the DOM, so nothing flashes.
 */
const listeners = new Set<() => void>();

function subscribePreferences(onChange: () => void): () => void {
  listeners.add(onChange);
  window.addEventListener("storage", onChange);
  return () => {
    listeners.delete(onChange);
    window.removeEventListener("storage", onChange);
  };
}

function subscribeToColorScheme(onChange: () => void): () => void {
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  media.addEventListener("change", onChange);
  return () => media.removeEventListener("change", onChange);
}

const readTheme = () => readStored<ThemePreference>(THEME_STORAGE_KEY, ["system", "light", "dark"], "system");
const readMotion = () => readStored<MotionPreference>(MOTION_STORAGE_KEY, ["system", "reduce", "allow"], "system");

function store(key: string, value: string): void {
  writeStored(key, value);
  listeners.forEach((listener) => listener());
}

const setTheme = (next: ThemePreference) => store(THEME_STORAGE_KEY, next);
const setMotion = (next: MotionPreference) => store(MOTION_STORAGE_KEY, next);

export function ThemeProvider({ children }: { children: ReactNode }) {
  const theme = useSyncExternalStore(subscribePreferences, readTheme, () => "system" as const);
  const motion = useSyncExternalStore(subscribePreferences, readMotion, () => "system" as const);
  const systemDark = useSyncExternalStore(subscribeToColorScheme, systemPrefersDark, () => false);
  const resolvedTheme: "light" | "dark" = theme === "system" ? (systemDark ? "dark" : "light") : theme;

  useEffect(() => {
    applyTheme(theme);
  }, [theme, systemDark]);

  useEffect(() => applyMotion(motion), [motion]);

  const value = useMemo(() => ({ theme, resolvedTheme, setTheme, motion, setMotion }), [theme, resolvedTheme, motion]);
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const context = useContext(ThemeContext);
  if (!context) throw new Error("useTheme must be used inside ThemeProvider");
  return context;
}
