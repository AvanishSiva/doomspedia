/** The Doomspedia API: POST /ask and GET /health, as rag/api.py defines them. */

export type Citation = { n: number; page_title: string | null; source_url: string | null }
export type Chunk = {
  n: number
  page_title: string | null
  section_heading: string | null
  text: string
  score: number
  url: string | null
}
export type Timings = { route: number; retrieve: number; generate: number; total: number }
export type AskResponse = {
  answer: string
  tool: string
  citations: Citation[]
  chunks: Chunk[]
  timings_ms: Timings
  cached: boolean
  degraded: boolean
}

export type AskResult =
  | { kind: "ok"; data: AskResponse }
  | { kind: "limited"; resetAt: string | null }
  | { kind: "error"; message: string }

export type Health = "online" | "resting" | "offline" | "checking"

/** Where the API lives. In dev, Vite proxies /api to it (see vite.config.ts). */
export const API_URL = (import.meta.env.VITE_API_URL ?? "/api").replace(/\/$/, "")

const KEY_STORAGE = "doomspedia-recruiter-key"

/**
 * A recruiter link looks like https://…/?key=TOKEN. The key goes to sessionStorage and is removed from the
 * address bar at once, so it doesn't end up in screenshots, history or referrers.
 */
export function captureRecruiterKey(): boolean {
  if (typeof window === "undefined") return false
  const url = new URL(window.location.href)
  const key = url.searchParams.get("key")
  if (key) {
    sessionStorage.setItem(KEY_STORAGE, key)
    url.searchParams.delete("key")
    window.history.replaceState(null, "", url.toString())
  }
  return Boolean(sessionStorage.getItem(KEY_STORAGE))
}

function mockMode(): string | null {
  if (!import.meta.env.DEV) return null
  return new URLSearchParams(window.location.search).get("mock")
}

export async function ask(question: string, after: number | null, signal?: AbortSignal): Promise<AskResult> {
  const mock = mockMode()
  if (mock !== null) return (await import("./mock")).mockAsk(question, mock, signal)

  const headers: Record<string, string> = { "Content-Type": "application/json" }
  const key = sessionStorage.getItem(KEY_STORAGE)
  if (key) headers["X-Recruiter-Token"] = key

  let res: Response
  try {
    res = await fetch(`${API_URL}/ask`, {
      method: "POST",
      headers,
      body: JSON.stringify({ question, after }),
      signal,
    })
  } catch (e) {
    if (signal?.aborted) throw e
    return { kind: "error", message: "Couldn't reach the archive. Check your connection and try again." }
  }

  if (res.status === 429) {
    const body = await res.json().catch(() => ({}))
    return { kind: "limited", resetAt: typeof body.reset_at === "string" ? body.reset_at : null }
  }
  if (res.status === 422) return { kind: "error", message: "A question has to be between 1 and 500 characters." }
  if (!res.ok) {
    return { kind: "error", message: `The archive couldn't answer that (HTTP ${res.status}). Try again in a minute.` }
  }
  return { kind: "ok", data: (await res.json()) as AskResponse }
}

export async function checkHealth(signal?: AbortSignal): Promise<Health> {
  const mock = mockMode()
  if (mock !== null) return mock === "resting" ? "resting" : "online"
  try {
    const res = await fetch(`${API_URL}/health`, { signal })
    if (!res.ok) return "offline"
    const body = await res.json()
    if (!body?.checks?.qdrant?.ok) return "offline"
    return body?.checks?.llm?.ok ? "online" : "resting"
  } catch {
    return signal?.aborted ? "checking" : "offline"
  }
}

/** Friendly names for the router's tools. */
export const TOOL_LABELS: Record<string, { name: string; blurb: string }> = {
  lore_search: { name: "Lore search", blurb: "searched the story sections of every film, series and character page" },
  timeline: { name: "Timeline", blurb: "read the releases in order, from the watch path" },
  character_lookup: { name: "Character file", blurb: "went straight to one character's page" },
}

export function toolLabel(tool: string) {
  return TOOL_LABELS[tool] ?? { name: tool.replace(/_/g, " "), blurb: "" }
}
