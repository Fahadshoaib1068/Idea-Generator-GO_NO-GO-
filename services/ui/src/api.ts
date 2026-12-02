// The only way the UI talks to the system: the gateway (M1), at the address
// given at runtime in /config.js.
import type {
  Card,
  ChallengeResponse,
  CompareResponse,
  Dimension,
  IdeaSummary,
  IdeaVersion,
  Profile,
  RunEvent,
  RunStatus,
} from "./types";

declare global {
  interface Window {
    __CONFIG__?: { apiBase?: string };
  }
}

export function apiBase(): string {
  return (window.__CONFIG__?.apiBase ?? "/api/v1").replace(/\/$/, "");
}

const TOKEN_KEY = "iv_token";

export const auth = {
  get token(): string | null {
    return localStorage.getItem(TOKEN_KEY);
  },
  set(token: string | null) {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  },
};

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (auth.token) headers.Authorization = `Bearer ${auth.token}`;
  const response = await fetch(apiBase() + path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    let code = "error";
    let message = `${response.status} ${response.statusText}`;
    try {
      const err = await response.json();
      code = err.error?.code ?? code;
      message = err.error?.message ?? message;
      const details = err.error?.details;
      if (Array.isArray(details) && details[0]?.msg) message += `: ${details[0].msg}`;
    } catch {
      /* not JSON */
    }
    if (response.status === 401) auth.set(null);
    throw new ApiError(response.status, code, message);
  }
  return (await response.json()) as T;
}

export const api = {
  register: (email: string, password: string) =>
    request<{ access_token: string }>("POST", "/auth/register", { email, password }),
  login: (email: string, password: string) =>
    request<{ access_token: string }>("POST", "/auth/login", { email, password }),
  getProfile: () => request<Profile>("GET", "/profile"),
  putProfile: (profile: Profile) => request<Profile>("PUT", "/profile", profile),
  discover: (niche: string | null, maxIdeas: number) =>
    request<{ run_id: string }>("POST", "/discover", { niche, max_ideas: maxIdeas }),
  validate: (title: string, text: string) =>
    request<{ run_id: string }>("POST", "/validate", { title, text }),
  run: (runId: string) => request<RunStatus>("GET", `/runs/${runId}`),
  answer: (runId: string, questionId: string, answer: string) =>
    request<RunStatus>("POST", `/runs/${runId}/answer`, { question_id: questionId, answer }),
  approve: (runId: string, approvalId: string, decision: "approve" | "decline") =>
    request<RunStatus>("POST", `/runs/${runId}/approve`, { approval_id: approvalId, decision }),
  ideas: () => request<IdeaSummary[]>("GET", "/ideas"),
  versions: (ideaId: string) => request<IdeaVersion[]>("GET", `/ideas/${ideaId}/versions`),
  compare: (a: string, b: string) => request<CompareResponse>("GET", `/compare?a=${a}&b=${b}`),
  whatif: (ideaId: string, version: number, change: string) =>
    request<{ run_id: string }>("POST", `/ideas/${ideaId}/whatif`, { version, change }),
  challenge: (ideaId: string, version: number, dimension: Dimension, claim: string, evidenceIds: string[]) =>
    request<ChallengeResponse>("POST", `/ideas/${ideaId}/challenge`, {
      version,
      dimension,
      claim,
      evidence_ids: evidenceIds,
    }),
  card: (cardId: string) => request<Card>("GET", `/cards/${cardId}`),
};

/** Parse a Server-Sent Events text chunk stream into events (exported for tests). */
export function parseSse(buffer: string): { events: RunEvent[]; rest: string } {
  const events: RunEvent[] = [];
  const blocks = buffer.split("\n\n");
  const rest = blocks.pop() ?? "";
  for (const block of blocks) {
    const data = block
      .split("\n")
      .filter((line) => line.startsWith("data: "))
      .map((line) => line.slice(6))
      .join("\n");
    if (data) {
      try {
        events.push(JSON.parse(data) as RunEvent);
      } catch {
        /* ignore malformed */
      }
    }
  }
  return { events, rest };
}

/** Follow a run's live events (U3). EventSource cannot send the bearer token,
 * so this reads the SSE stream with fetch. Returns a function that stops it. */
export function followRun(runId: string, onEvent: (event: RunEvent) => void, after = -1): () => void {
  const controller = new AbortController();
  (async () => {
    const headers: Record<string, string> = {};
    if (auth.token) headers.Authorization = `Bearer ${auth.token}`;
    if (after >= 0) headers["Last-Event-ID"] = String(after);
    const response = await fetch(`${apiBase()}/runs/${runId}/events`, {
      headers,
      signal: controller.signal,
    });
    if (!response.body) return;
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parsed = parseSse(buffer);
      buffer = parsed.rest;
      parsed.events.forEach(onEvent);
    }
  })().catch(() => {
    /* stream closed or aborted */
  });
  return () => controller.abort();
}
