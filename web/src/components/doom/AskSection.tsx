import { useCallback, useEffect, useId, useRef, useState } from "react"
import { ArrowUp, History, KeyRound, Trash2 } from "lucide-react"
import { ask, captureRecruiterKey, checkHealth, type Health } from "@/lib/api"
import { RELEASES } from "@/data/releases"
import { cn } from "@/lib/utils"
import { Emblem } from "./Emblem"
import { Exchange, type ExchangeItem } from "./Exchange"
import { StatusPill } from "./StatusPill"

const MAX = 500
const HISTORY_KEY = "doomspedia-history"
const EXAMPLES = [
  "Who is Doctor Doom?",
  "What should I watch before Avengers: Doomsday?",
  "Which old X-Men actors are coming back in Avengers: Doomsday?",
  "What happened to Kang after Quantumania?",
  "Who are the New Avengers?",
  "How did Deadpool end up fighting the TVA?",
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

  return (
    <section id="ask" className="throne-room grain relative scroll-mt-0 px-4 pt-20 pb-24 sm:px-6 sm:pt-28">
      <div className="relative z-10 mx-auto max-w-3xl">
        <div className="flex flex-col items-center text-center">
          <Emblem className="size-16 drop-shadow-[0_8px_24px_rgba(87,196,142,0.25)]" />
          <p className="label-type mt-5 text-xs uppercase text-gold">The Latverian archive</p>
          <h2 className="mt-3 font-royal text-4xl font-bold tracking-[0.04em] text-[#eef2ef] sm:text-5xl">Ask Doomspedia</h2>
          <p className="mt-4 max-w-xl text-base leading-7 text-steel-dim">
            Anything about the MCU before <span className="text-steel">Avengers: Doomsday</span>. Every answer comes from
            the wiki, with its sources, and says so when it doesn't know.
          </p>
          <div className="mt-5 flex flex-wrap justify-center gap-2">
            <StatusPill health={health} />
            {recruiter && (
              <span className="label-type inline-flex items-center gap-2 rounded-full border border-gold/40 px-3 py-1 text-[11px] uppercase text-gold">
                <KeyRound className="size-3" /> Recruiter access: no daily limit
              </span>
            )}
          </div>
        </div>
        <hr className="gilt-rule mx-auto mt-10 w-2/3" />

        <form
          className="plate mt-10 rounded-lg p-3 sm:p-4"
          onSubmit={(e) => {
            e.preventDefault()
            submit()
          }}
        >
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
            rows={3}
            maxLength={MAX + 50}
            placeholder="Ask the archive. Who rules Latveria? What has Bucky done since Endgame?"
            aria-describedby={ids.hint}
            aria-invalid={over}
            className="block w-full resize-none bg-transparent px-2 pt-1 text-[17px] leading-7 text-[#eef2ef] placeholder:text-steel-dim/60 focus:outline-none"
          />
          <div className="mt-2 flex flex-wrap items-center gap-3 border-t border-gunmetal pt-3">
            <label htmlFor={ids.after} className="label-type text-[11px] uppercase text-steel-dim">Timeline</label>
            <select
              id={ids.after}
              value={after ?? ""}
              onChange={(e) => setAfter(e.target.value ? Number(e.target.value) : null)}
              className="max-w-[16rem] rounded-sm border border-gunmetal bg-crypt px-2 py-1.5 text-sm text-steel focus-visible:outline-2 focus-visible:outline-gold"
            >
              <option value="">Everything</option>
              {AFTER_OPTIONS.map((r) => (
                <option key={r.order} value={r.order + 1}>Only after {r.title} ({r.year})</option>
              ))}
            </select>
            <div className="ml-auto flex items-center gap-3">
            <span id={ids.hint} className={cn("font-mono text-[11px]", over ? "text-ember" : "text-steel-dim/70")}>
              {question.length}/{MAX}
              <span className="hidden md:inline"> · Enter to ask</span>
            </span>
            <button
              type="submit"
              disabled={!question.trim() || over || busy}
              aria-label="Ask"
              className="inline-flex h-10 items-center gap-2 rounded-md bg-gold px-4 font-royal text-sm font-bold tracking-wider text-obsidian shadow-[0_0_0_1px_rgba(0,0,0,0.4),0_8px_24px_-8px_rgba(201,162,74,0.6)] transition-colors hover:bg-gold-bright focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-gold disabled:cursor-not-allowed disabled:opacity-40"
            >
              {busy ? "Consulting" : "Ask"}
              <ArrowUp className="size-4" />
            </button>
            </div>
          </div>
        </form>

        {items.length === 0 && (
          <div className="mt-8">
            <p className="label-type mb-3 text-center text-[11px] uppercase text-steel-dim">Or start with one of these</p>
            <ul className="flex flex-wrap justify-center gap-2">
              {EXAMPLES.map((q) => (
                <li key={q}>
                  <button
                    onClick={() => submit(q)}
                    disabled={busy}
                    className="rounded-full border border-gunmetal bg-vault/70 px-3.5 py-1.5 text-left text-sm text-steel transition-colors hover:border-cloak-glow/60 hover:text-[#eef2ef] focus-visible:outline-2 focus-visible:outline-gold disabled:opacity-40"
                  >
                    {q}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}

        {items.length > 0 && (
          <div className="mt-10 space-y-6">
            {items.length > 1 && (
              <div className="flex items-center justify-between">
                <p className="label-type flex items-center gap-2 text-[11px] uppercase text-steel-dim">
                  <History className="size-3.5" /> Newest first
                </p>
                <button
                  onClick={() => setItems((prev) => prev.filter((i) => i.result === null))}
                  className="label-type inline-flex items-center gap-1.5 text-[11px] uppercase text-steel-dim hover:text-ember focus-visible:outline-2 focus-visible:outline-gold"
                >
                  <Trash2 className="size-3.5" /> Clear
                </button>
              </div>
            )}
            {items.map((item) => (
              <Exchange key={item.id} item={item} onRetry={retry} />
            ))}
          </div>
        )}
      </div>
    </section>
  )
}
