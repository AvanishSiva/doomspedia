import { Database, ListOrdered, ScanSearch, ScrollText, ShieldCheck, Signpost } from "lucide-react"
import { CHARACTER_COUNT, RELEASES } from "@/data/releases"

const STEPS = [
  { icon: Signpost, title: "Route", text: "Claude Haiku reads the question and picks a tool: lore search, the release timeline, or one character's file." },
  { icon: ScanSearch, title: "Search", text: "Hybrid search over the wiki: nomic-embed vectors plus BM25 keywords, in Qdrant, filtered by release order when you ask about “after” a film." },
  { icon: ListOrdered, title: "Rerank", text: "A cross-encoder rereads the best 50 passages and keeps the few that actually answer the question." },
  { icon: ScrollText, title: "Answer", text: "Haiku writes the answer from those passages only, cites every claim, and says “I don't know” when the wiki doesn't say." },
]

const STATS = [
  { value: "3,468", label: "passages indexed" },
  { value: String(RELEASES.length), label: "films and series" },
  { value: String(CHARACTER_COUNT), label: "character pages" },
  { value: "93.3%", label: "right page in the top 5" },
  { value: "43/43", label: "questions routed right" },
]

export function HowItWorks() {
  return (
    <section id="how" className="relative border-t border-gunmetal bg-crypt px-4 py-20 sm:px-6 sm:py-24">
      <div className="mx-auto max-w-5xl">
        <p className="label-type text-center text-xs uppercase text-gold">Under the mask</p>
        <h2 className="mt-3 text-center font-royal text-3xl font-bold tracking-[0.04em] text-[#eef2ef] sm:text-4xl">How Doomspedia answers</h2>
        <hr className="gilt-rule mx-auto mt-8 w-1/2" />

        <ol className="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {STEPS.map((s, i) => (
            <li key={s.title} className="plate rounded-lg p-5 pt-7">
              <div className="flex items-center gap-3">
                <span className="flex size-9 items-center justify-center rounded-md border border-cloak/60 bg-cloak-deep text-cloak-glow">
                  <s.icon className="size-4.5" />
                </span>
                <span className="font-mono text-xs text-gold">0{i + 1}</span>
              </div>
              <h3 className="mt-4 font-royal text-lg font-semibold tracking-wide text-[#eef2ef]">{s.title}</h3>
              <p className="mt-2 text-sm leading-6 text-steel-dim">{s.text}</p>
            </li>
          ))}
        </ol>

        <dl className="mt-12 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-gunmetal bg-gunmetal sm:grid-cols-5">
          {STATS.map((s) => (
            <div key={s.label} className="bg-vault px-4 py-5 text-center">
              <dt className="sr-only">{s.label}</dt>
              <dd className="font-royal text-2xl font-bold text-gold-bright">{s.value}</dd>
              <dd className="mt-1 text-xs text-steel-dim">{s.label}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-3 text-center text-xs text-steel-dim/80">Search measured on 30 hand-written questions, routing on 43, with typos and vague ones on purpose.</p>

        <div className="mt-12 grid gap-4 sm:grid-cols-2">
          <div className="plate flex gap-4 rounded-lg p-5 pt-7">
            <Database className="mt-0.5 size-5 shrink-0 text-gold" />
            <div>
              <h3 className="font-royal font-semibold tracking-wide text-[#eef2ef]">An answer cache</h3>
              <p className="mt-1.5 text-sm leading-6 text-steel-dim">
                A question asked before, even worded differently, comes back in milliseconds. If the model is down, cached
                answers still work.
              </p>
            </div>
          </div>
          <div className="plate flex gap-4 rounded-lg p-5 pt-7">
            <ShieldCheck className="mt-0.5 size-5 shrink-0 text-gold" />
            <div>
              <h3 className="font-royal font-semibold tracking-wide text-[#eef2ef]">Guarded, and cheap to run</h3>
              <p className="mt-1.5 text-sm leading-6 text-steel-dim">
                A daily limit per visitor, kept in DynamoDB with the IP hashed. It runs on AWS Lambda, deployed with
                Terraform and GitHub Actions.
              </p>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}
