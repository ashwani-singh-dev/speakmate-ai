export type ThemePreference = "system" | "light" | "dark";
export type MotionPreference = "system" | "reduce" | "allow";

export const THEME_STORAGE_KEY = "speakmate-theme";
export const MOTION_STORAGE_KEY = "speakmate-motion";

/**
 * Runs synchronously in <head> before paint. Kept tiny and dependency-free;
 * every storage access is guarded because storage can be unavailable.
 */
export const THEME_INIT_SCRIPT = `(function(){try{var d=document.documentElement;var t=localStorage.getItem("${THEME_STORAGE_KEY}")||"system";var dark=t==="dark"||(t==="system"&&window.matchMedia("(prefers-color-scheme: dark)").matches);d.classList.toggle("dark",dark);var m=localStorage.getItem("${MOTION_STORAGE_KEY}");if(m==="reduce"||m==="allow"){d.setAttribute("data-motion",m)}}catch(e){}})()`;

export function readStored<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const value = window.localStorage.getItem(key);
    return value && (allowed as readonly string[]).includes(value) ? (value as T) : fallback;
  } catch {
    return fallback;
  }
}

export function writeStored(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // Storage may be disabled (private mode); the preference simply won't persist.
  }
}

export function systemPrefersDark(): boolean {
  return typeof window !== "undefined" && window.matchMedia("(prefers-color-scheme: dark)").matches;
}

export function applyTheme(preference: ThemePreference): "light" | "dark" {
  const resolved = preference === "system" ? (systemPrefersDark() ? "dark" : "light") : preference;
  document.documentElement.classList.toggle("dark", resolved === "dark");
  return resolved;
}

export function applyMotion(preference: MotionPreference): void {
  const root = document.documentElement;
  if (preference === "system") root.removeAttribute("data-motion");
  else root.setAttribute("data-motion", preference);
}
