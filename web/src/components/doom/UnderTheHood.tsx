import { useState } from "react"
import { ExternalLink } from "lucide-react"
import type { AskResponse } from "@/lib/api"
import { toolLabel } from "@/lib/api"
import { cn } from "@/lib/utils"

const STAGES = [
  { key: "route", label: "Route", color: "bg-gold", hint: "Claude Haiku picks a tool" },
  { key: "retrieve", label: "Retrieve", color: "bg-cloak-glow", hint: "hybrid search, then rerank" },
  { key: "generate", label: "Generate", color: "bg-steel-dim", hint: "Claude Haiku writes the answer" },
] as const

const fmt = (ms: number) => (ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${ms} ms`)

export function UnderTheHood({ data }: { data: AskResponse }) {
  const [tab, setTab] = useState<"timings" | "passages">("timings")
  const t = data.timings_ms
  const parts = STAGES.map((s) => ({ ...s, ms: t[s.key] }))
  const sum = parts.reduce((a, p) => a + p.ms, 0)
  const tool = toolLabel(data.tool)

  return (
    <div className="rounded-md border border-gunmetal bg-crypt/80">
      <div role="tablist" aria-label="Under the hood" className="flex border-b border-gunmetal">
        {(["timings", "passages"] as const).map((k) => (
          <button
            key={k}
            role="tab"
            aria-selected={tab === k}
            onClick={() => setTab(k)}
            className={cn(
              "label-type relative px-4 py-2.5 text-xs uppercase transition-colors focus-visible:outline-2 focus-visible:outline-gold",
              tab === k ? "text-gold-bright" : "text-steel-dim hover:text-steel",
            )}
          >
            {k === "timings" ? "Timings" : `Passages (${data.chunks.length})`}
            {tab === k && <span className="absolute inset-x-3 -bottom-px h-px bg-gold" />}
          </button>
        ))}
      </div>

      {tab === "timings" ? (
        <div className="space-y-4 p-4">
          <p className="text-sm text-steel-dim">
            Router chose <span className="text-steel">{tool.name}</span>
            {tool.blurb && <>: it {tool.blurb}</>}.
          </p>
          {data.cached ? (
            <p className="text-sm text-steel-dim">
              Served from the answer cache in <span className="text-cloak-glow">{fmt(t.total)}</span>: no search and no model call.
            </p>
          ) : (
            <>
              <div className="flex h-3 overflow-hidden rounded-sm bg-gunmetal" aria-hidden="true">
                {parts.map((p) => (
                  <div key={p.key} className={p.color} style={{ width: sum ? `${(p.ms / sum) * 100}%` : "0%" }} />
                ))}
              </div>
              <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {parts.map((p) => (
                  <div key={p.key}>
                    <dt className="flex items-center gap-2 text-xs text-steel-dim">
                      <span className={cn("size-2 rounded-sm", p.color)} aria-hidden="true" />
                      {p.label}
                    </dt>
                    <dd className="font-mono text-sm text-steel">{fmt(p.ms)}</dd>
                    <dd className="text-[11px] text-steel-dim/80">{p.hint}</dd>
                  </div>
                ))}
                <div>
                  <dt className="text-xs text-steel-dim">Total</dt>
                  <dd className="font-mono text-sm text-gold-bright">{fmt(t.total)}</dd>
                  <dd className="text-[11px] text-steel-dim/80">on the server</dd>
                </div>
              </dl>
            </>
          )}
        </div>
      ) : (
        <Passages data={data} />
      )}
    </div>
  )
}

function Passages({ data }: { data: AskResponse }) {
  if (data.chunks.length === 0) {
    return (
      <p className="p-4 text-sm text-steel-dim">
        {data.cached ? "A cached answer keeps its sources but not the passages it was written from." : "No passages were retrieved."}
      </p>
    )
  }
  const scores = data.chunks.map((c) => c.score)
  const lo = Math.min(...scores), hi = Math.max(...scores)
  return (
    <ol className="divide-y divide-gunmetal">
      {data.chunks.map((c) => {
        const rel = hi === lo ? 1 : (c.score - lo) / (hi - lo)
        return (
          <li key={c.n} className="p-4">
            <details className="group">
              <summary className="flex cursor-pointer list-none items-start gap-3 focus-visible:outline-2 focus-visible:outline-gold [&::-webkit-details-marker]:hidden">
                <span className="mt-0.5 font-mono text-xs text-gold">{String(c.n).padStart(2, "0")}</span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm text-steel">
                    {c.page_title ?? "Untitled page"}
                    {c.section_heading && <span className="text-steel-dim"> · {c.section_heading}</span>}
                  </span>
                  <span className="mt-1.5 flex items-center gap-2">
                    <span className="h-1 w-28 overflow-hidden rounded-full bg-gunmetal" aria-hidden="true">
                      <span className="block h-full bg-cloak-glow/80" style={{ width: `${8 + rel * 92}%` }} />
                    </span>
                    <span className="font-mono text-[11px] text-steel-dim">rerank {c.score.toFixed(2)}</span>
                  </span>
                </span>
                <span className="label-type text-[11px] text-steel-dim group-open:hidden">read</span>
                <span className="label-type hidden text-[11px] text-steel-dim group-open:inline">close</span>
              </summary>
              <p className="mt-3 ml-7 border-l border-gunmetal pl-3 text-sm leading-6 text-steel-dim">{c.text}</p>
              {c.url && (
                <a href={c.url} target="_blank" rel="noreferrer" className="mt-2 ml-7 inline-flex items-center gap-1 text-xs text-gold hover:text-gold-bright">
                  Open the page <ExternalLink className="size-3" />
                </a>
              )}
            </details>
          </li>
        )
      })}
    </ol>
  )
}
