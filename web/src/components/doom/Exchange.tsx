import { useEffect, useState } from "react"
import { Check, ChevronDown, CircleAlert, Copy, ExternalLink, Hourglass, Zap } from "lucide-react"
import type { AskResult } from "@/lib/api"
import { toolLabel } from "@/lib/api"
import { RELEASES } from "@/data/releases"
import { cn } from "@/lib/utils"

const DAILY_LIMIT = Number(import.meta.env.VITE_DAILY_LIMIT ?? 10)
import { AnswerText } from "./AnswerText"
import { UnderTheHood } from "./UnderTheHood"

export type ExchangeItem = {
  id: string
  question: string
  after: number | null
  askedAt: number
  result: AskResult | null // null while waiting
}

export function Exchange({ item, onRetry }: { item: ExchangeItem; onRetry: (item: ExchangeItem) => void }) {
  const afterTitle = item.after !== null ? RELEASES.find((r) => r.order === (item.after ?? 0) - 1)?.title : null
  return (
    <article className="plate rounded-lg px-5 py-6 sm:px-8 sm:py-8" aria-busy={item.result === null}>
      <header className="mb-5 flex flex-wrap items-baseline gap-x-3 gap-y-1 pr-4">
        <span className="label-type text-[11px] uppercase text-gold">Query</span>
        <h3 className="font-royal text-lg font-semibold tracking-wide text-[#eef2ef] sm:text-xl">{item.question}</h3>
        {afterTitle && (
          <span className="label-type rounded-sm border border-gunmetal px-2 py-0.5 text-[10px] uppercase text-steel-dim">
            only after {afterTitle}
          </span>
        )}
      </header>
      {item.result === null ? <Pending /> : <Outcome item={item} result={item.result} onRetry={onRetry} />}
    </article>
  )
}

/** The API isn't streamed, so the stages here are the order of work, not live progress. */
const STEPS = ["Routing the question", "Searching 3,468 passages", "Reranking the best 50", "Writing the answer"]

function Pending() {
  const [step, setStep] = useState(0)
  useEffect(() => {
    const times = [900, 1900, 2700]
    const timers = times.map((ms, i) => setTimeout(() => setStep(i + 1), ms))
    return () => timers.forEach(clearTimeout)
  }, [])
  return (
    <div role="status" aria-live="polite">
      <ol className="space-y-2.5">
        {STEPS.map((s, i) => (
          <li key={s} className={cn("flex items-center gap-3 text-sm transition-colors", i <= step ? "text-steel" : "text-steel-dim/50")}>
            <span
              className={cn(
                "size-2 rounded-full",
                i < step ? "bg-cloak-glow" : i === step ? "bg-gold forge-pulse" : "bg-gunmetal",
              )}
              aria-hidden="true"
            />
            {s}
            {i === step && <span className="sr-only">(in progress)</span>}
          </li>
        ))}
      </ol>
      <div className="relative mt-6 h-px overflow-hidden bg-gunmetal" aria-hidden="true">
        <div className="forge-sweep absolute inset-y-0 w-1/3 bg-gradient-to-r from-transparent via-gold to-transparent" />
      </div>
      <p className="mt-3 text-xs text-steel-dim">A fresh answer takes about 5 seconds; one asked before comes back at once.</p>
    </div>
  )
}

function Outcome({ item, result, onRetry }: { item: ExchangeItem; result: AskResult; onRetry: (i: ExchangeItem) => void }) {
  if (result.kind === "limited") return <Limited resetAt={result.resetAt} />
  if (result.kind === "error") {
    return (
      <div className="flex flex-wrap items-start gap-3 rounded-md border border-ember/40 bg-ember/10 p-4 text-sm text-[#f1d4c9]" role="alert">
        <CircleAlert className="mt-0.5 size-4 shrink-0 text-ember" />
        <p className="flex-1">{result.message}</p>
        <button
          onClick={() => onRetry(item)}
          className="label-type rounded-sm border border-ember/50 px-3 py-1 text-xs uppercase text-ember hover:bg-ember hover:text-obsidian focus-visible:outline-2 focus-visible:outline-gold"
        >
          Try again
        </button>
      </div>
    )
  }
  return <Answer data={result.data} />
}

function Answer({ data }: { data: Extract<AskResult, { kind: "ok" }>["data"] }) {
  const [open, setOpen] = useState(false)
  const [copied, setCopied] = useState(false)
  const tool = toolLabel(data.tool)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(data.answer)
      setCopied(true)
      setTimeout(() => setCopied(false), 1600)
    } catch {
      /* clipboard blocked: nothing to do */
    }
  }
  return (
    <div aria-live="polite">
      <div className="mb-4 flex flex-wrap gap-2">
        <Badge className="border-cloak/60 text-cloak-glow">{tool.name}</Badge>
        {data.cached && (
          <Badge className="border-gold/50 text-gold-bright">
            <Zap className="size-3" /> From the cache
          </Badge>
        )}
        {data.degraded && <Badge className="border-ember/50 text-ember">AI resting: cached answers only</Badge>}
        <Badge className="border-gunmetal text-steel-dim">{(data.timings_ms.total / 1000).toFixed(1)} s</Badge>
      </div>

      <AnswerText text={data.answer} citations={data.citations} />

      {data.citations.length > 0 && (
        <section className="mt-7" aria-label="Sources">
          <h4 className="label-type mb-3 text-[11px] uppercase text-gold">Sources</h4>
          <ol className="grid gap-2 sm:grid-cols-2">
            {data.citations.map((c) => (
              <li key={c.n} id={`source-${c.n}`}>
                {c.source_url ? (
                  <a
                    href={c.source_url}
                    target="_blank"
                    rel="noreferrer"
                    className="group flex items-center gap-3 rounded-md border border-gunmetal bg-crypt/60 px-3 py-2 text-sm text-steel transition-colors hover:border-gold/60 focus-visible:outline-2 focus-visible:outline-gold"
                  >
                    <span className="font-mono text-xs text-gold">{c.n}</span>
                    <span className="min-w-0 flex-1 truncate">{c.page_title ?? c.source_url}</span>
                    <ExternalLink className="size-3.5 text-steel-dim group-hover:text-gold" />
                  </a>
                ) : (
                  <span className="flex items-center gap-3 rounded-md border border-gunmetal bg-crypt/60 px-3 py-2 text-sm text-steel">
                    <span className="font-mono text-xs text-gold">{c.n}</span>
                    <span className="truncate">{c.page_title ?? "Unknown page"}</span>
                  </span>
                )}
              </li>
            ))}
          </ol>
        </section>
      )}

      <div className="mt-6 flex flex-wrap items-center gap-2">
        <button
          onClick={() => setOpen((o) => !o)}
          aria-expanded={open}
          className="label-type inline-flex items-center gap-2 rounded-sm border border-gunmetal px-3 py-1.5 text-xs uppercase text-steel hover:border-gold/60 hover:text-gold-bright focus-visible:outline-2 focus-visible:outline-gold"
        >
          Under the hood
          <ChevronDown className={cn("size-3.5 transition-transform", open && "rotate-180")} />
        </button>
        <button
          onClick={copy}
          className="label-type inline-flex items-center gap-2 rounded-sm border border-gunmetal px-3 py-1.5 text-xs uppercase text-steel hover:border-gold/60 hover:text-gold-bright focus-visible:outline-2 focus-visible:outline-gold"
        >
          {copied ? <Check className="size-3.5 text-cloak-glow" /> : <Copy className="size-3.5" />}
          {copied ? "Copied" : "Copy answer"}
        </button>
      </div>
      {open && (
        <div className="mt-4">
          <UnderTheHood data={data} />
        </div>
      )}
    </div>
  )
}

function Badge({ className, children }: { className?: string; children: React.ReactNode }) {
  return (
    <span className={cn("label-type inline-flex items-center gap-1.5 rounded-sm border px-2 py-0.5 text-[11px] uppercase", className)}>
      {children}
    </span>
  )
}

function Limited({ resetAt }: { resetAt: string | null }) {
  const reset = resetAt ? new Date(resetAt) : null
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 30_000)
    return () => clearInterval(t)
  }, [])
  const left = reset ? Math.max(0, reset.getTime() - now) : 0
  const h = Math.floor(left / 3_600_000), m = Math.floor((left % 3_600_000) / 60_000)
  return (
    <div className="flex items-start gap-4 rounded-md border border-gold/40 bg-gold/5 p-5" role="alert">
      <Hourglass className="mt-0.5 size-5 shrink-0 text-gold" />
      <div className="text-sm leading-6 text-steel">
        <p className="font-royal text-base font-semibold text-gold-bright">Doom grants {DAILY_LIMIT} questions a day.</p>
        <p className="mt-1 text-steel-dim">
          You've used today's. They come back
          {reset ? (
            <> at <span className="text-steel">{reset.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span> your time
              {left > 0 && <>, in {h > 0 ? `${h} h ` : ""}{m} min</>}.</>
          ) : (
            <> at midnight UTC.</>
          )}{" "}
          Answers you've already seen stay on this page.
        </p>
      </div>
    </div>
  )
}
