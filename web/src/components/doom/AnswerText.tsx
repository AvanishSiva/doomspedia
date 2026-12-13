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
    <div className="space-y-4 text-base leading-7 text-steel">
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
    "mx-0.5 inline-grid size-[1.15rem] -translate-y-1.5 place-items-center rounded-full bg-cloak/50 align-baseline text-[10px] leading-none tabular-nums text-cloak-glow transition-colors hover:bg-cloak-glow hover:text-obsidian focus-visible:outline-2 focus-visible:outline-cloak-glow"
  return c?.source_url ? (
    <a href={c.source_url} target="_blank" rel="noreferrer" className={cls} title={label} aria-label={`Source ${n}: ${label}`}>
      {n}
    </a>
  ) : (
    <a href={`#source-${n}`} className={cls} title={label} aria-label={`Source ${n}: ${label}`}>{n}</a>
  )
}
