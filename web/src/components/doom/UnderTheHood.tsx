import { useState } from "react"
import type { AskResponse } from "@/lib/api"
import { toolLabel } from "@/lib/api"
import { cn } from "@/lib/utils"

const fmt = (ms: number) => (ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${ms} ms`)

export function UnderTheHood({ data }: { data: AskResponse }) {
  const [tab, setTab] = useState<"timings" | "passages">("timings")
  const t = data.timings_ms
  const tool = toolLabel(data.tool)

  return (
    <div className="rounded-lg bg-crypt px-4 py-3 text-[13px] text-steel-dim">
      <div role="tablist" aria-label="Details" className="flex gap-4">
        {(["timings", "passages"] as const).map((k) => (
          <button
            key={k}
            role="tab"
            aria-selected={tab === k}
            onClick={() => setTab(k)}
            className={cn("transition-colors", tab === k ? "text-steel" : "hover:text-steel")}
          >
            {k === "timings" ? "Timings" : `Passages (${data.chunks.length})`}
          </button>
        ))}
      </div>

      {tab === "timings" ? (
        <div className="mt-3 space-y-1.5 leading-6">
          <p>
            Routed to <span className="text-steel">{tool.name}</span>
            {tool.blurb && <>, which {tool.blurb}</>}.
          </p>
          {data.cached ? (
            <p>From the answer cache in {fmt(t.total)}: no search, no model call.</p>
          ) : (
            <p className="tabular-nums">
              Route {fmt(t.route)} · Retrieve {fmt(t.retrieve)} · Generate {fmt(t.generate)} ·{" "}
              <span className="text-steel">Total {fmt(t.total)}</span>
            </p>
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
      <p className="mt-3">
        {data.cached ? "A cached answer keeps its sources but not the passages behind it." : "No passages were retrieved."}
      </p>
    )
  }
  return (
    <ol className="mt-3 space-y-2">
      {data.chunks.map((c) => (
        <li key={c.n}>
          <details className="group">
            <summary className="flex cursor-pointer list-none gap-2.5 [&::-webkit-details-marker]:hidden">
              <span className="w-4 shrink-0 text-right tabular-nums">{c.n}</span>
              <span className="min-w-0 flex-1 truncate text-steel group-hover:text-[#eef2ef]">
                {c.page_title ?? "Untitled page"}
                {c.section_heading && <span className="text-steel-dim"> · {c.section_heading}</span>}
              </span>
              <span className="tabular-nums">{c.score.toFixed(2)}</span>
            </summary>
            <p className="mt-2 mb-3 ml-6.5 leading-6">
              {c.text}
              {c.url && (
                <> <a href={c.url} target="_blank" rel="noreferrer" className="text-steel underline underline-offset-4 hover:text-[#eef2ef]">Source</a></>
              )}
            </p>
          </details>
        </li>
      ))}
    </ol>
  )
}
