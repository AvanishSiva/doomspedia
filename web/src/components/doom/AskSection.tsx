import { useCallback, useEffect, useId, useRef, useState } from "react"
import { ArrowUp } from "lucide-react"
import { ask, captureRecruiterKey, checkHealth, type Health } from "@/lib/api"
import { RELEASES } from "@/data/releases"
import { cn } from "@/lib/utils"
import { Exchange, type ExchangeItem } from "./Exchange"

const MAX = 500
const HISTORY_KEY = "doomspedia-history"
const EXAMPLES = [
  "Who is Doctor Doom?",
  "What should I watch before Avengers: Doomsday?",
  "What happened to Kang after Quantumania?",
]

/** "Only what happened after X" sends after = X's release order + 1 (the API keeps release_order >= after). */
const AFTER_OPTIONS = RELEASES.slice(0, -1)

function loadHistory(): ExchangeItem[] {
  try {
    const raw = localStorage.getItem(HISTORY_KEY)
    const items = raw ? (JSON.parse(raw) as ExchangeItem[]) : []
    return items.filter((i) => i.result && i.result.kind === "ok").slice(0, 12)
  } catch {
    return []
  }
}

export function AskSection() {
  const [question, setQuestion] = useState("")
  const [after, setAfter] = useState<number | null>(null)
  const [items, setItems] = useState<ExchangeItem[]>(loadHistory)
  const [health, setHealth] = useState<Health>("checking")
  // reads ?key= once (and strips it from the address bar)
  const [recruiter] = useState(captureRecruiterKey)
  const busy = items.some((i) => i.result === null)
  const abortRef = useRef<AbortController | null>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const ids = { q: useId(), after: useId(), hint: useId() }

  useEffect(() => {
    const ctrl = new AbortController()
    checkHealth(ctrl.signal).then(setHealth)
    return () => ctrl.abort()
  }, [])

  // keep answered questions across reloads (errors and limits are not worth keeping)
  useEffect(() => {
    const keep = items.filter((i) => i.result && i.result.kind === "ok").slice(0, 12)
    localStorage.setItem(HISTORY_KEY, JSON.stringify(keep))
  }, [items])

  const run = useCallback(async (item: ExchangeItem) => {
    abortRef.current?.abort()
    const ctrl = new AbortController()
    abortRef.current = ctrl
    try {
      const result = await ask(item.question, item.after, ctrl.signal)
      setItems((prev) => prev.map((i) => (i.id === item.id ? { ...i, result } : i)))
      if (result.kind === "ok" && result.data.degraded) setHealth("resting")
    } catch {
      /* aborted: a newer question replaced this one */
    }
  }, [])

  const submit = (text = question) => {
    const q = text.trim()
    if (!q || q.length > MAX || busy) return
    const item: ExchangeItem = { id: crypto.randomUUID(), question: q, after, askedAt: Date.now(), result: null }
    setItems((prev) => [item, ...prev.filter((i) => i.result !== null)])
    setQuestion("")
    void run(item)
  }

  const retry = (item: ExchangeItem) => {
    const fresh = { ...item, result: null }
    setItems((prev) => prev.map((i) => (i.id === item.id ? fresh : i)))
    void run(fresh)
  }

  const over = question.length > MAX
  const status =
    health === "resting" ? "The model is resting: only answers already given are available."
    : health === "offline" ? "The archive can't be reached right now."
    : null

  return (
    <section id="ask" className="relative scroll-mt-0 overflow-hidden bg-obsidian px-5 pt-24 pb-28 sm:pt-32">
      {/* a faint green glow behind the heading */}
      {/* starts in the comic's last colour (#0d2a1e, the flood) so there's no seam, then fades to the page's black */}
      <div aria-hidden="true" className="pointer-events-none absolute inset-x-0 top-0 h-[48rem]"
           style={{ background: "linear-gradient(to bottom, #0d2a1e 0%, #0b2218 18%, #08130e 55%, #060807 100%)" }} />
      {/* where the sigil carried down from the comic comes to rest (CarriedSigil draws it) */}
      <div aria-hidden="true" data-sigil-anchor="" className="pointer-events-none absolute left-1/2 top-6 size-[30rem] -translate-x-1/2 sm:size-[38rem]" />

      <div className="relative z-10 mx-auto max-w-2xl">
        <div className="text-center">
          <h2 className="font-royal text-3xl font-semibold tracking-wide text-[#eef2ef] sm:text-5xl">Ask Doomspedia</h2>
          <div className="mx-auto mt-5 h-px w-16 bg-gradient-to-r from-transparent via-gold/70 to-transparent" />
          <p className="mx-auto mt-5 max-w-md text-[15px] leading-7 text-steel-dim">
            Anything about the MCU before Avengers: Doomsday. Every answer comes from the wiki, with its sources.
          </p>
          <p role="status" className="mt-4 inline-flex flex-wrap items-center justify-center gap-x-4 gap-y-1 text-[13px] text-steel-dim">
            <span className="inline-flex items-center gap-2">
              <span className={cn("size-1.5 rounded-full",
                health === "online" ? "bg-cloak-glow shadow-[0_0_8px_#57c48e]"
                : health === "checking" ? "animate-pulse bg-steel-dim"
                : health === "resting" ? "bg-gold" : "bg-ember")} aria-hidden="true" />
              {status ?? (health === "checking" ? "Connecting" : "Online")}
            </span>
            {recruiter && <span className="text-gold">Recruiter access: no daily limit</span>}
          </p>
        </div>

        <form
          className="mt-10"
          onSubmit={(e) => {
            e.preventDefault()
            submit()
          }}
        >
          <div className="flex items-end gap-3 rounded-2xl border border-gunmetal bg-crypt/90 px-5 py-4 shadow-[0_20px_60px_-30px_rgba(0,0,0,0.9)] backdrop-blur transition-[border-color,box-shadow] focus-within:border-cloak-glow/40 focus-within:shadow-[0_0_0_4px_rgba(87,196,142,0.07),0_20px_60px_-30px_rgba(0,0,0,0.9)]">
            <label htmlFor={ids.q} className="sr-only">Your question</label>
            <textarea
              ref={inputRef}
              id={ids.q}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault()
                  submit()
                }
              }}
              rows={1}
              maxLength={MAX + 50}
              placeholder="Who rules Latveria? What should I watch before Doomsday?"
              aria-describedby={ids.hint}
              aria-invalid={over}
              className="field-sizing-content block max-h-48 min-h-7 w-full resize-none bg-transparent text-base leading-7 text-[#eef2ef] placeholder:text-steel-dim/60 focus:outline-none"
            />
            <button
              type="submit"
              disabled={!question.trim() || over || busy}
              aria-label="Ask"
              className="grid size-9 shrink-0 place-items-center rounded-full bg-cloak-glow text-obsidian transition-[background-color,opacity] hover:bg-[#7fdcab] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cloak-glow disabled:bg-gunmetal disabled:text-steel-dim"
            >
              <ArrowUp className="size-4" />
            </button>
          </div>
          <div className="mt-3 flex items-center justify-between gap-4 px-1 text-[13px] text-steel-dim">
            <label className="inline-flex items-center gap-1.5 rounded-full border border-gunmetal px-3 py-1 transition-colors hover:border-rivet">
              <span>Timeline</span>
              <select
                id={ids.after}
                value={after ?? ""}
                onChange={(e) => setAfter(e.target.value ? Number(e.target.value) : null)}
                className="field-sizing-content max-w-[16rem] cursor-pointer truncate bg-transparent text-steel hover:text-[#eef2ef] focus-visible:outline-2 focus-visible:outline-cloak-glow"
              >
                <option value="">everything</option>
                {AFTER_OPTIONS.map((r) => (
                  <option key={r.order} value={r.order + 1}>after {r.title}</option>
                ))}
              </select>
            </label>
            <span id={ids.hint} className={cn("tabular-nums", over ? "text-ember" : question.length > MAX * 0.8 ? "" : "invisible")}>
              {question.length}/{MAX}
            </span>
          </div>
        </form>

        {items.length === 0 && (
          <ul className="mt-10 flex flex-wrap justify-center gap-2">
            {EXAMPLES.map((q) => (
              <li key={q}>
                <button
                  onClick={() => submit(q)}
                  disabled={busy}
                  className="rounded-full border border-gunmetal bg-crypt/60 px-4 py-2 text-left text-sm text-steel-dim transition-colors hover:border-cloak-glow/40 hover:text-[#eef2ef] focus-visible:outline-2 focus-visible:outline-cloak-glow disabled:opacity-40"
                >
                  {q}
                </button>
              </li>
            ))}
          </ul>
        )}

        {items.length > 0 && (
          <div className="mt-12 space-y-5">
            {items.map((item) => (
              <Exchange key={item.id} item={item} onRetry={retry} />
            ))}
            {items.length > 1 && (
              <button
                onClick={() => setItems((prev) => prev.filter((i) => i.result === null))}
                className="mx-auto block pt-3 text-[13px] text-steel-dim/70 hover:text-steel focus-visible:outline-2 focus-visible:outline-cloak-glow"
              >
                Clear history
              </button>
            )}
          </div>
        )}
      </div>
    </section>
  )
}
