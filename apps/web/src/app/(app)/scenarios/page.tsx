import type { Metadata } from "next";

import { ScenarioLibrary } from "@/features/scenarios/scenario-library";

export const metadata: Metadata = { title: "Practice library" };

export default function ScenariosPage() {
  return <ScenarioLibrary />;
}
