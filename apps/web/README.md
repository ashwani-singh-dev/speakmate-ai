# SpeakMate AI — web app

Next.js 16 (App Router, TypeScript strict, Tailwind CSS v4, shadcn/ui on Radix) frontend for
SpeakMate. It talks to the FastAPI backend in `apps/api` through a typed client generated from the
API's OpenAPI document (`packages/shared-contracts`).

```bash
pnpm dev            # http://localhost:3000 (expects the API on NEXT_PUBLIC_API_BASE_URL)
pnpm test           # vitest unit tests
pnpm test:e2e       # Playwright browser tests on the real local stack (servers running)
pnpm lint && pnpm typecheck && pnpm build
```

Structure: `src/app` (routes), `src/features/*` (dashboard, scenarios, conversation studio,
feedback, history, progress, settings), `src/components` (shell, shared and `ui/` primitives),
`src/lib/api` (typed client and query hooks), `public/worklets` (microphone AudioWorklet).

From the repository root, `make dev` runs the API and this app together. See the root
[README](../../README.md) and [docs](../../docs).
