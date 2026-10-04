/**
 * Renders a script that runs during HTML parsing on the server-rendered page. On the client
 * the tag is inert (`text/plain`), which avoids React's "script tag while rendering" warning;
 * `suppressHydrationWarning` covers the intentional type mismatch. (Pattern from the Next.js
 * "Preventing flash before hydration" guide.)
 */
export function InlineScript({ html }: { html: string }) {
  return (
    <script
      type={typeof window === "undefined" ? "text/javascript" : "text/plain"}
      suppressHydrationWarning
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}
