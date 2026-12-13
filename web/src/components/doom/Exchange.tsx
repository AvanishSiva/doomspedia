import { useState } from "react"
import { Check, Copy } from "lucide-react"
import type { AskResult } from "@/lib/api"
import { toolLabel } from "@/lib/api"
import { RELEASES } from "@/data/releases"
import { AnswerText } from "./AnswerText"
import { UnderTheHood } from "./UnderTheHood"
import { DoomSigil } from "./DoomSigil"

const DAILY_LIMIT = Number(import.meta.env.VITE_DAILY_LIMIT ?? 10)
const NETWORK_LIMIT = Number(import.meta.env.VITE_NETWORK_LIMIT ?? 40)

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
    <article className="rounded-2xl border border-gunmetal bg-crypt/70 px-5 py-6 sm:px-7" aria-busy={item.result === null}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h3 className="text-lg font-medium text-[#eef2ef]">{item.question}</h3>
        {afterTitle && <span className="text-[12px] text-steel-dim">After {afterTitle}</span>}
      </div>
      <div className="mt-4 border-t border-gunmetal/70 pt-5">
        {item.result === null ? <Pending /> : <Outcome item={item} result={item.result} onRetry={onRetry} />}
      </div>
    </article>
  )
}

function Pending() {
  return (
    <p role="status" aria-live="polite" className="flex items-center gap-3 text-[15px] text-steel-dim">
      <DoomSigil className="size-6 motion-safe:animate-[spin_3s_linear_infinite]" />
      Searching the archive…
    </p>
  )
}

function Outcome({ item, result, onRetry }: { item: ExchangeItem; result: AskResult; onRetry: (i: ExchangeItem) => void }) {
  if (result.kind === "limited") return <Limited resetAt={result.resetAt} scope={result.scope} />
  if (result.kind === "error") {
    return (
      <p role="alert" className="text-[15px] text-steel-dim">
        <span className="text-ember">{result.message}</span>{" "}
        <button onClick={() => onRetry(item)} className="text-steel underline underline-offset-4 hover:text-[#eef2ef]">
          Try again
        </button>
      </p>
    )
  }
  return <Answer data={result.data} />
}

function Answer({ data }: { data: Extract<AskResult, { kind: "ok" }>["data"] }) {
  const [open, setOpen] = useState(false)
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(data.answer)
      setCopied(true)
      setTimeout(() => setCopied(false), 1600)
    } catch {
      /* clipboard blocked: nothing to do */
    }
  }
  const meta = [
    toolLabel(data.tool).name,
    `${(data.timings_ms.total / 1000).toFixed(1)} s`,
    data.cached && "cached",
    data.degraded && "model resting",
  ].filter(Boolean).join(" · ")

  return (
    <div aria-live="polite">
      <AnswerText text={data.answer} citations={data.citations} />

      {data.citations.length > 0 && (
        <ol className="mt-6 flex flex-wrap gap-2 text-[13px]" aria-label="Sources">
          {data.citations.map((c) => {
            const body = (
              <>
                <span className="grid size-5 place-items-center rounded-full bg-cloak/50 text-[11px] tabular-nums text-cloak-glow">{c.n}</span>
                <span className="max-w-[16rem] truncate">{c.page_title ?? c.source_url ?? "Unknown page"}</span>
              </>
            )
            const cls = "inline-flex items-center gap-2 rounded-full border border-gunmetal bg-obsidian/50 py-1 pr-3 pl-1 text-steel-dim transition-colors"
            return (
              <li key={c.n} id={`source-${c.n}`}>
                {c.source_url ? (
                  <a href={c.source_url} target="_blank" rel="noreferrer" className={cls + " hover:border-cloak-glow/40 hover:text-[#eef2ef]"}>{body}</a>
                ) : (
                  <span className={cls}>{body}</span>
                )}
              </li>
            )
          })}
        </ol>
      )}

      <div className="mt-5 flex items-center gap-4 text-[13px] text-steel-dim/80">
        <span className="inline-flex items-center gap-2">
          <span className={data.cached ? "size-1.5 rounded-full bg-gold" : "size-1.5 rounded-full bg-cloak-glow"} aria-hidden="true" />
          {meta}
        </span>
        <button onClick={() => setOpen((o) => !o)} aria-expanded={open} className="hover:text-steel">
          {open ? "Hide details" : "Details"}
        </button>
        <button onClick={copy} aria-label="Copy answer" className="ml-auto hover:text-steel">
          {copied ? <Check className="size-3.5 text-cloak-glow" /> : <Copy className="size-3.5" />}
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

function Limited({ resetAt, scope }: { resetAt: string | null; scope: "device" | "network" }) {
  const reset = resetAt ? new Date(resetAt) : null
  return (
    <p role="alert" className="text-[15px] leading-7 text-steel-dim">
      {scope === "network"
        ? `Your network has used today's ${NETWORK_LIMIT} questions, shared by everyone on it.`
        : `That's today's ${DAILY_LIMIT} questions for this browser.`}{" "}
      More at{" "}
      {reset ? reset.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) + " your time" : "midnight UTC"}.
    </p>
  )
}
