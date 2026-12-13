import { useEffect, useRef } from "react"
import { DoomSigil } from "./DoomSigil"

const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2)
const clamp = (t: number) => Math.min(1, Math.max(0, t))
/** Once settled behind the Ask heading, the sigil turns on its own at this many degrees a second. */
const IDLE_SPEED = 12

/**
 * The sigil from the comic's last panel, carried down into the Ask section.
 * While the Ask section scrolls in, this fixed copy takes over from the comic's sigil (which is hidden
 * with data-carried), detaches from where it ended, and drifts, shrinks and fades into the
 * [data-sigil-anchor] box behind the Ask heading. From there it stays on that box, turning with the
 * scroll and, once it has arrived, slowly on its own for as long as it's on screen (not with reduced motion).
 */
export function CarriedSigil() {
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const el = ref.current
    if (!el) return
    let start: { x: number; y: number; size: number; opacity: number; scroll: number } | null = null
    let frame = 0
    let drift = 0 // degrees turned on its own since it arrived
    let last = 0
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)")

    const update = (now: number) => {
      frame = 0
      const dt = last ? Math.min(0.1, (now - last) / 1000) : 0
      last = now
      const ask = document.getElementById("ask")
      const anchor = document.querySelector<HTMLElement>("[data-sigil-anchor]")
      const source = document.querySelector<HTMLElement>(".isc-sigil")
      if (!ask || !anchor) return
      const vh = window.innerHeight
      const t = clamp((vh - ask.getBoundingClientRect().top) / (vh * 0.9))
      const scroll = window.scrollY

      if (t <= 0) {
        // the comic still owns the sigil
        source?.removeAttribute("data-carried")
        el.style.visibility = "hidden"
        start = null
        drift = 0 // back in the comic: the next hand-over starts in step with the comic's spin
        last = 0
        return
      }
      if (!start && source && source.style.visibility !== "hidden") {
        // the hand-over starts from wherever the comic's sigil is at this moment
        const r = source.getBoundingClientRect()
        start = { x: r.left + r.width / 2, y: r.top + r.height / 2, size: r.width,
                  opacity: Number(source.style.opacity || 0.35), scroll }
      }

      source?.setAttribute("data-carried", "")
      const a = anchor.getBoundingClientRect()
      const end = { x: a.left + a.width / 2, y: a.top + a.height / 2, size: a.width, opacity: 0.08 }
      const from = start ?? { ...end, scroll }
      const k = ease(t)
      const size = from.size + (end.size - from.size) * k
      const x = from.x + (end.x - from.x) * k
      const y = from.y + (end.y - from.y) * k
      el.style.width = el.style.height = size + "px"
      el.style.transform = `translate3d(${(x - size / 2).toFixed(1)}px,${(y - size / 2).toFixed(1)}px,0)`
      el.style.opacity = (from.opacity + (end.opacity - from.opacity) * k).toFixed(3)
      // arrived and on screen: keep turning on its own, one frame at a time
      const idle = t >= 1 && a.bottom > 0 && a.top < vh && !reduced.matches
      if (idle) drift += dt * IDLE_SPEED
      // the comic ends at a spin of 900; keep turning with the page scroll from there
      el.style.setProperty("--sigil-spin", (900 + (scroll - from.scroll) * 0.25 + drift).toFixed(1))
      el.style.visibility = "visible"
      if (idle) schedule()
      else last = 0
    }

    const schedule = () => { if (!frame) frame = requestAnimationFrame(update) }
    window.addEventListener("scroll", schedule, { capture: true, passive: true })
    window.addEventListener("resize", schedule)
    schedule()
    return () => {
      window.removeEventListener("scroll", schedule, { capture: true })
      window.removeEventListener("resize", schedule)
      if (frame) cancelAnimationFrame(frame)
    }
  }, [])

  return (
    <div ref={ref} aria-hidden="true" className="pointer-events-none fixed top-0 left-0 z-[1]" style={{ visibility: "hidden" }}>
      <DoomSigil className="size-full" />
    </div>
  )
}
