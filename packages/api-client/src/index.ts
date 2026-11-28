/**
 * Typed client for the PharmNetix API. Types are generated from the backend's OpenAPI spec:
 *     npm run gen:api        (with the API running on 127.0.0.1:8000)
 * so the front end and back end cannot drift apart silently.
 */
import createClient, { type Middleware } from "openapi-fetch";
import type { components, paths } from "./schema";

export type { components, paths };
export type Schemas = components["schemas"];

export type ApiErrorDetail = { field?: string; issue?: string };

/** Mirrors the backend error envelope: {"error": {code, message, details, request_id}}. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: ApiErrorDetail[];
  readonly requestId: string | null;

  constructor(
    status: number,
    code: string,
    message: string,
    details: ApiErrorDetail[] = [],
    requestId: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }

  /** The first error message for a given field, for showing next to that input. */
  fieldError(field: string): string | undefined {
    return this.details.find((d) => d.field === field)?.issue;
  }
}

type ErrorEnvelope = {
  error?: { code?: string; message?: string; details?: ApiErrorDetail[]; request_id?: string };
};

export function toApiError(status: number, body: unknown): ApiError {
  const e = (body as ErrorEnvelope | undefined)?.error;
  if (e?.message) {
    return new ApiError(
      status,
      e.code ?? "error",
      e.message,
      e.details ?? [],
      e.request_id ?? null,
    );
  }
  return new ApiError(status, "network_error", "Could not reach the server. Please try again.");
}

type Result<T> = { data?: T; error?: unknown; response: Response };

/** Return the data or throw an ApiError, so callers (React Query) get one error type. */
export async function unwrap<T>(promise: Promise<Result<T>>): Promise<T> {
  let result: Result<T>;
  try {
    result = await promise;
  } catch {
    throw new ApiError(0, "network_error", "Could not reach the server. Please try again.");
  }
  if (result.error !== undefined || !result.response.ok) {
    throw toApiError(result.response.status, result.error);
  }
  return result.data as T;
}

export function createApi(options: { baseUrl?: string; onUnauthorized?: () => void } = {}) {
  const client = createClient<paths>({ baseUrl: options.baseUrl ?? "", credentials: "include" });

  const sessionWatch: Middleware = {
    onResponse({ request, response }) {
      const isLogin = new URL(request.url).pathname.endsWith("/auth/login");
      if (response.status === 401 && !isLogin) options.onUnauthorized?.();
    },
  };
  client.use(sessionWatch);
  return client;
}

export type Api = ReturnType<typeof createApi>;
