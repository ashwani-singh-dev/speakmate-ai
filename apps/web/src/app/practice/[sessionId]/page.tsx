import type { Metadata } from "next";

import { Studio } from "@/features/conversation/components/studio";

export const metadata: Metadata = { title: "Conversation studio" };

export default async function PracticePage(props: PageProps<"/practice/[sessionId]">) {
  const { sessionId } = await props.params;
  return <Studio sessionId={sessionId} />;
}
