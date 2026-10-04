"use client";

import { PageHeader } from "@/components/common/states";
import { AccessibilitySection, AppearanceSection } from "@/features/settings/appearance-section";
import { CredentialsSection } from "@/features/settings/credentials-section";
import { DefaultsSection } from "@/features/settings/defaults-section";
import { DiagnosticsSection } from "@/features/settings/diagnostics-section";
import { MicrophoneSection } from "@/features/settings/microphone-section";
import { PrivacySection } from "@/features/settings/privacy-section";
import { ProvidersSection } from "@/features/settings/providers-section";
import { StorageSection } from "@/features/settings/storage-section";

const SECTIONS = [
  ["defaults", "Practice defaults"],
  ["providers", "AI providers"],
  ["microphone", "Microphone & audio"],
  ["privacy", "Privacy & data"],
  ["appearance", "Appearance"],
  ["accessibility", "Accessibility"],
  ["storage", "Storage & models"],
  ["diagnostics", "Diagnostics"],
  ["credentials", "Cloud credentials"],
] as const;

export function SettingsView() {
  return (
    <div>
      <PageHeader title="Settings" description="Providers, privacy, accessibility and diagnostics for this Mac." />
      <div className="grid gap-8 lg:grid-cols-[200px_minmax(0,1fr)]">
        <nav aria-label="Settings sections" className="lg:sticky lg:top-10 lg:self-start">
          <ul className="-mx-4 flex gap-1 overflow-x-auto px-4 pb-1 lg:mx-0 lg:flex-col lg:overflow-visible lg:px-0">
            {SECTIONS.map(([id, label]) => (
              <li key={id} className="shrink-0">
                <a
                  href={`#${id}`}
                  className="block rounded-lg px-3 py-1.5 text-sm whitespace-nowrap text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                  {label}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <div className="min-w-0 space-y-6 [&>section]:scroll-mt-20">
          <DefaultsSection />
          <ProvidersSection />
          <MicrophoneSection />
          <PrivacySection />
          <AppearanceSection />
          <AccessibilitySection />
          <StorageSection />
          <DiagnosticsSection />
          <CredentialsSection />
        </div>
      </div>
    </div>
  );
}
