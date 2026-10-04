import type { Metadata } from "next";

import { SessionReview } from "@/features/feedback/session-review";

export const metadata: Metadata = { title: "Session review" };

export default async function SessionReviewPage(props: PageProps<"/sessions/[sessionId]">) {
  const { sessionId } = await props.params;
  return <SessionReview sessionId={sessionId} />;
}
