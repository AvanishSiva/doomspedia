/** The Doomspedia API: POST /ask and GET /health, as rag/api.py defines them. */
import { trackSearch } from "./meta"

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
  | { kind: "limited"; resetAt: string | null; scope: "device" | "network" }
  | { kind: "error"; message: string }

export type Health = "online" | "resting" | "offline" | "checking"

/** Where the API lives. In dev, Vite proxies /api to it (see vite.config.ts). */
export const API_URL = (import.meta.env.VITE_API_URL ?? "/api").replace(/\/$/, "")

const KEY_STORAGE = "doomspedia-recruiter-key"
const CLIENT_STORAGE = "doomspedia-client-id"

/**
 * A random ID for this browser, so the daily limit is counted per browser rather than per network
 * (people on one Wi-Fi share an IP). It identifies nothing about the person and is only sent to the API.
 */
export function clientId(): string | null {
  try {
    let id = localStorage.getItem(CLIENT_STORAGE)
    if (!id) {
      id = crypto.randomUUID()
      localStorage.setItem(CLIENT_STORAGE, id)
    }
    return id
  } catch {
    return null // storage blocked: the API falls back to the per-IP limit
  }
}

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
  const id = clientId()
  if (id) headers["X-Client-Id"] = id
  const meta = trackSearch()

  let res: Response
  try {
    res = await fetch(`${API_URL}/ask`, {
      method: "POST",
      headers,
      body: JSON.stringify(meta ? { question, after, meta } : { question, after }), 
      signal,
    })
  } catch (e) {
    if (signal?.aborted) throw e
    return { kind: "error", message: "Couldn't reach the archive. Check your connection and try again." }
  }

  if (res.status === 429) {
    const body = await res.json().catch(() => ({}))
    return {
      kind: "limited",
      resetAt: typeof body.reset_at === "string" ? body.reset_at : null,
      scope: body.scope === "network" ? "network" : "device",
    }
  }
  if (res.status === 422) return { kind: "error", message: "A question has to be between 1 and 500 characters." }
  if (!res.ok) {
    return { kind: "error", message: `The archive couldn't answer that (HTTP ${res.status}). Try again in a minute.` }
  }
  // A crashed Lambda can still come back as 200, with the runtime's error JSON instead of an answer.
  const data = await res.json().catch(() => null)
  if (!isAskResponse(data)) {
    return { kind: "error", message: "The archive stumbled on that one. Try again in a moment." }
  }
  return { kind: "ok", data }
}

function isAskResponse(d: unknown): d is AskResponse {
  const r = d as Partial<AskResponse> | null
  return (
    !!r && typeof r.answer === "string" && typeof r.tool === "string" &&
    Array.isArray(r.citations) && Array.isArray(r.chunks) && typeof r.timings_ms?.total === "number"
  )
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
  out_of_scope: { name: "Not about the MCU", blurb: "saw the question isn't about the MCU, so it skipped the search" },
}

export function toolLabel(tool: string) {
  return TOOL_LABELS[tool] ?? { name: tool.replace(/_/g, " "), blurb: "" }
}
