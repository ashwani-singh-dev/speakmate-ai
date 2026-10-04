import createClient from "openapi-fetch";

import type { paths } from "@speakmate/contracts";

export const API_BASE_URL = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8765").replace(/\/$/, "");
export const WS_BASE_URL = API_BASE_URL.replace(/^http/, "ws");

/**
 * Every state-changing request carries this header. Browsers cannot add a custom
 * header cross-origin without a CORS preflight, which the API refuses for foreign
 * origins — this is the API's CSRF protection.
 */
export const CLIENT_HEADER = { "X-SpeakMate-Client": "web" } as const;

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly recovery?: string;
  readonly details?: unknown;

  constructor(status: number, code: string, message: string, recovery?: string, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.recovery = recovery;
    this.details = details;
  }
}

export const API_UNREACHABLE = "api_unreachable";

export function unreachableError(): ApiError {
  return new ApiError(
    0,
    API_UNREACHABLE,
    `Can't reach the SpeakMate API at ${API_BASE_URL}.`,
    "Start it with `make dev` (or `make api`) from the project folder, then retry.",
  );
}

// `fetch` is resolved per call (not captured at import), so tests and polyfills can replace it.
export const api = createClient<paths>({
  baseUrl: API_BASE_URL,
  headers: CLIENT_HEADER,
  fetch: (input: Request) => globalThis.fetch(input),
});

interface ErrorBody {
  error?: { code?: string; message?: string; recovery?: string; details?: unknown };
}

export function toApiError(status: number, body: unknown): ApiError {
  const error = (body as ErrorBody | undefined)?.error;
  return new ApiError(
    status,
    error?.code ?? "http_error",
    error?.message ?? `The request failed (HTTP ${status}).`,
    error?.recovery,
    error?.details,
  );
}

type FetchResult<T> = { data?: T; error?: unknown; response: Response };

/** Resolve an openapi-fetch call to its data, or throw a typed ApiError. */
export async function unwrap<T>(request: Promise<FetchResult<T>>): Promise<T> {
  let result: FetchResult<T>;
  try {
    result = await request;
  } catch (cause) {
    if (cause instanceof ApiError) throw cause;
    throw unreachableError();
  }
  if (!result.response.ok || result.error !== undefined) {
    throw toApiError(result.response.status, result.error);
  }
  return result.data as T;
}

export function describeError(error: unknown): { title: string; message: string; recovery?: string } {
  if (error instanceof ApiError) {
    return {
      title: error.code === API_UNREACHABLE ? "SpeakMate API is not running" : "Something went wrong",
      message: error.message,
      recovery: error.recovery,
    };
  }
  return { title: "Something went wrong", message: error instanceof Error ? error.message : String(error) };
}
