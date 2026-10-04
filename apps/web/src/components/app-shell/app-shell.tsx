"use client";

import {
  BarChart3,
  History,
  Home,
  Laptop,
  LibraryBig,
  Moon,
  Settings,
  ShieldCheck,
  ShieldAlert,
  Sun,
  WifiOff,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { Logo, LogoMark } from "@/components/brand/logo";
import { useTheme } from "@/components/theme-provider";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { useProviders } from "@/lib/api/hooks";
import type { ThemePreference } from "@/lib/theme";
import { cn } from "@/lib/utils";

interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  match: (path: string) => boolean;
}

const NAV: NavItem[] = [
  { href: "/", label: "Home", icon: Home, match: (p) => p === "/" },
  { href: "/scenarios", label: "Practice", icon: LibraryBig, match: (p) => p.startsWith("/scenarios") },
  { href: "/history", label: "History", icon: History, match: (p) => p.startsWith("/history") || p.startsWith("/sessions") },
  { href: "/progress", label: "Progress", icon: BarChart3, match: (p) => p.startsWith("/progress") },
  { href: "/settings", label: "Settings", icon: Settings, match: (p) => p.startsWith("/settings") },
];

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  return (
    <div className="flex min-h-dvh">
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-primary px-3 py-2 text-primary-foreground focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >
        Skip to content
      </a>

      {/* Desktop sidebar */}
      <aside className="sticky top-0 hidden h-dvh w-64 shrink-0 flex-col border-r bg-sidebar px-4 py-5 lg:flex">
        <Link href="/" className="rounded-lg px-2 py-1" aria-label="SpeakMate home">
          <Logo />
        </Link>
        <nav aria-label="Main" className="mt-8 flex flex-col gap-1">
          {NAV.map((item) => (
            <NavLink key={item.href} item={item} active={item.match(pathname)} />
          ))}
        </nav>
        <div className="mt-auto space-y-3">
          <ModeIndicator />
          <div className="flex items-center justify-between px-1">
            <span className="text-xs text-muted-foreground">Appearance</span>
            <ThemeMenu />
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Mobile top bar */}
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b bg-background/85 px-4 backdrop-blur lg:hidden">
          <Link href="/" aria-label="SpeakMate home" className="rounded-lg">
            <span className="flex items-center gap-2">
              <LogoMark className="size-7" />
              <span className="font-semibold tracking-tight">SpeakMate</span>
            </span>
          </Link>
          <div className="flex items-center gap-1">
            <ModeIndicator compact />
            <ThemeMenu />
          </div>
        </header>

        <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 pt-6 pb-28 sm:px-6 lg:px-10 lg:pt-10 lg:pb-16">
          {children}
        </main>

        {/* Mobile bottom navigation */}
        <nav
          aria-label="Main"
          className="fixed inset-x-0 bottom-0 z-30 border-t bg-background/95 pb-[env(safe-area-inset-bottom)] backdrop-blur lg:hidden"
        >
          <ul className="mx-auto grid max-w-lg grid-cols-5">
            {NAV.map((item) => {
              const active = item.match(pathname);
              const Icon = item.icon;
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "flex flex-col items-center gap-1 py-2.5 text-[0.7rem] font-medium transition-colors",
                      active ? "text-primary" : "text-muted-foreground hover:text-foreground",
                    )}
                  >
                    <Icon className="size-5" aria-hidden />
                    {item.label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>
      </div>
    </div>
  );
}

function NavLink({ item, active }: { item: NavItem; active: boolean }) {
  const Icon = item.icon;
  return (
    <Link
      href={item.href}
      aria-current={active ? "page" : undefined}
      className={cn(
        "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
        active
          ? "bg-sidebar-accent text-sidebar-accent-foreground"
          : "text-muted-foreground hover:bg-sidebar-accent/60 hover:text-foreground",
      )}
    >
      <Icon className={cn("size-[1.1rem]", active && "text-primary")} aria-hidden />
      {item.label}
    </Link>
  );
}

/** Shows where AI processing happens, from the API's privacy summary (never assumed). */
function ModeIndicator({ compact = false }: { compact?: boolean }) {
  const { data, isError, isLoading } = useProviders({ refetchInterval: 60_000 });
  let icon: LucideIcon = ShieldCheck;
  let label = "Local mode";
  let detail = "Speech, language model and voice all run on this Mac.";
  let tone = "text-success";
  if (isLoading) {
    label = "Checking…";
    detail = "Checking where AI processing happens.";
    tone = "text-muted-foreground";
  } else if (isError || !data) {
    icon = WifiOff;
    label = "API offline";
    detail = "The SpeakMate API is not reachable. Start it with `make dev`.";
    tone = "text-danger";
  } else if (data.privacy.level === "cloud" || data.privacy.level === "network") {
    icon = ShieldAlert;
    label = data.privacy.level === "cloud" ? "Cloud in use" : "Network host";
    detail = "Some processing happens outside this Mac. See Settings → Privacy.";
    tone = "text-warning";
  } else if (data.privacy.level === "test") {
    label = "Test mode";
    detail = "Deterministic test providers are active.";
    tone = "text-info";
  }
  const Icon = icon;
  const content = (
    <Link
      href="/settings#privacy"
      className={cn(
        "flex items-center gap-2 rounded-lg text-xs font-medium",
        compact ? "px-2 py-1.5" : "border bg-surface-raised px-3 py-2.5",
      )}
      aria-label={`${label}. ${detail}`}
    >
      <Icon className={cn("size-4 shrink-0", tone)} aria-hidden />
      {compact ? <span className="sr-only">{label}</span> : <span className="leading-tight">{label}</span>}
    </Link>
  );
  return (
    <Tooltip>
      <TooltipTrigger asChild>{content}</TooltipTrigger>
      <TooltipContent side={compact ? "bottom" : "right"} className="max-w-60">
        {detail}
      </TooltipContent>
    </Tooltip>
  );
}

function ThemeMenu() {
  const { theme, setTheme, resolvedTheme } = useTheme();
  const Icon = resolvedTheme === "dark" ? Moon : Sun;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon" aria-label={`Theme: ${theme}`}>
          <Icon aria-hidden />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-40">
        <DropdownMenuLabel>Theme</DropdownMenuLabel>
        <DropdownMenuRadioGroup value={theme} onValueChange={(v) => setTheme(v as ThemePreference)}>
          <DropdownMenuRadioItem value="system">
            <Laptop aria-hidden /> System
          </DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="light">
            <Sun aria-hidden /> Light
          </DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="dark">
            <Moon aria-hidden /> Dark
          </DropdownMenuRadioItem>
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
