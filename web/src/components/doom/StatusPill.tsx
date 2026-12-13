import type { Health } from "@/lib/api"
import { cn } from "@/lib/utils"

const LOOK: Record<Health, { text: string; dot: string; ring: string }> = {
  checking: { text: "Checking the archive", dot: "bg-steel-dim forge-pulse", ring: "border-gunmetal text-steel-dim" },
  online: { text: "Archive online", dot: "bg-cloak-glow", ring: "border-cloak/60 text-cloak-glow" },
  resting: { text: "Resting: cached answers only", dot: "bg-gold", ring: "border-gold/40 text-gold" },
  offline: { text: "Archive unreachable", dot: "bg-ember", ring: "border-ember/40 text-ember" },
}

export function StatusPill({ health }: { health: Health }) {
  const look = LOOK[health]
  return (
    <span role="status" className={cn("label-type inline-flex items-center gap-2 rounded-full border px-3 py-1 text-[11px] uppercase", look.ring)}>
      <span className={cn("size-1.5 rounded-full", look.dot)} aria-hidden="true" />
      {look.text}
    </span>
  )
}
