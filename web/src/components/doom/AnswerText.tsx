import type { ReactNode } from "react"
import type { Citation } from "@/lib/api"

/**
 * The answer, with each [n] turned into a gold marker that links to its source.
 * Paragraphs split on blank lines; **bold** is the only markdown the model tends to use.
 */
export function AnswerText({ text, citations }: { text: string; citations: Citation[] }) {
  const byN = new Map(citations.map((c) => [c.n, c]))
  const paragraphs = text.trim().split(/\n\s*\n/)
  return (
    <div className="space-y-4 text-[17px] leading-8 text-steel">
      {paragraphs.map((p, i) => (
        <p key={i}>{inline(p, byN)}</p>
      ))}
    </div>
  )
}

function inline(text: string, byN: Map<number, Citation>): ReactNode[] {
  const out: ReactNode[] = []
  const re = /\[(\d+(?:\s*,\s*\d+)*)\]|\*\*([^*]+)\*\*|\n/g
  let last = 0
  let m: RegExpExecArray | null
  let k = 0
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index))
    if (m[1]) {
      for (const n of m[1].split(",").map((s) => Number(s.trim()))) out.push(<Cite key={k++} n={n} c={byN.get(n)} />)
    } else if (m[2]) {
      out.push(<strong key={k++} className="font-semibold text-[#eef2ef]">{m[2]}</strong>)
    } else {
      out.push(<br key={k++} />)
    }
    last = re.lastIndex
  }
  if (last < text.length) out.push(text.slice(last))
  return out
}

function Cite({ n, c }: { n: number; c?: Citation }) {
  const label = c?.page_title ?? `Source ${n}`
  const cls =
    "mx-0.5 inline-flex h-5 min-w-5 -translate-y-0.5 items-center justify-center rounded-sm border border-gold/50 bg-gold/10 px-1 align-middle font-mono text-[11px] leading-none text-gold-bright transition-colors hover:bg-gold hover:text-obsidian focus-visible:outline-2 focus-visible:outline-gold"
  return c?.source_url ? (
    <a href={c.source_url} target="_blank" rel="noreferrer" className={cls} title={label} aria-label={`Source ${n}: ${label}`}>
      {n}
    </a>
  ) : (
    <a href={`#source-${n}`} className={cls} title={label} aria-label={`Source ${n}: ${label}`}>{n}</a>
  )
}
