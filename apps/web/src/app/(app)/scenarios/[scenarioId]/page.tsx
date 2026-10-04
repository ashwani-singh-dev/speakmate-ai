import type { Metadata } from "next";

import { SessionSetup } from "@/features/scenarios/session-setup";

export const metadata: Metadata = { title: "Set up your session" };

export default async function ScenarioSetupPage(props: PageProps<"/scenarios/[scenarioId]">) {
  const { scenarioId } = await props.params;
  return <SessionSetup scenarioId={scenarioId} />;
}
