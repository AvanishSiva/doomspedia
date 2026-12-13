/**
 * Doom's rune sigil: a ring of runes and stars around a hexagram, a square and a circle.
 * Drawn here as plain SVG lines (no rune font needed). Spins with the CSS variable --sigil-spin
 * (degrees): the rune ring turns one way and the inner geometry the other.
 */

// Rune shapes as line segments in a 6 x 10 box ([x1, y1, x2, y2] each), after the Elder Futhark.
const RUNES: Record<string, number[][]> = {
  fehu: [[1, 0, 1, 10], [1, 2, 5, 0], [1, 5, 5, 3]],
  uruz: [[1, 0, 1, 10], [1, 0, 5, 3], [5, 3, 5, 10]],
  raido: [[1, 0, 1, 10], [1, 0, 5, 2.5], [5, 2.5, 1, 5], [1, 5, 5, 10]],
  kaunan: [[5, 1, 1, 5], [1, 5, 5, 9]],
  gebo: [[0.5, 1, 5.5, 9], [5.5, 1, 0.5, 9]],
  wunjo: [[1, 0, 1, 10], [1, 0, 5, 2.5], [5, 2.5, 1, 5]],
  naudiz: [[3, 0, 3, 10], [1, 3, 5, 6]],
  isa: [[3, 0, 3, 10]],
  algiz: [[3, 0, 3, 10], [3, 4, 0.5, 0.5], [3, 4, 5.5, 0.5]],
  sowilo: [[4.5, 0, 1.5, 3.5], [1.5, 3.5, 4.5, 6.5], [4.5, 6.5, 1.5, 10]],
  tiwaz: [[3, 0, 3, 10], [3, 0, 0.5, 3], [3, 0, 5.5, 3]],
  berkano: [[1, 0, 1, 10], [1, 0, 5, 2.5], [5, 2.5, 1, 5], [1, 5, 5, 7.5], [5, 7.5, 1, 10]],
  ehwaz: [[0.5, 0, 0.5, 10], [5.5, 0, 5.5, 10], [0.5, 0, 3, 3], [3, 3, 5.5, 0]],
  mannaz: [[0.5, 0, 0.5, 10], [5.5, 0, 5.5, 10], [0.5, 0, 5.5, 4.5], [5.5, 0, 0.5, 4.5]],
  laguz: [[1.5, 0, 1.5, 10], [1.5, 0, 5, 3]],
  dagaz: [[0.5, 0, 0.5, 10], [5.5, 0, 5.5, 10], [0.5, 0, 5.5, 10], [5.5, 0, 0.5, 10]],
  othala: [[3, 0, 5.5, 3], [5.5, 3, 0.5, 10], [3, 0, 0.5, 3], [0.5, 3, 5.5, 10]],
  jera: [[2.5, 1, 0.5, 4], [0.5, 4, 2.5, 7], [3.5, 3, 5.5, 6], [5.5, 6, 3.5, 9]],
}

// Five words of runes, each followed by a four-point star, like the reference.
const WORDS = [
  ["raido", "othala", "fehu", "mannaz", "raido"],
  ["mannaz", "othala", "ehwaz", "mannaz"],
  ["fehu", "ehwaz", "tiwaz", "fehu", "mannaz", "raido", "isa", "fehu"],
  ["kaunan", "othala", "gebo", "tiwaz", "raido", "othala", "raido"],
  ["mannaz", "fehu", "sowilo", "kaunan"],
  ["naudiz", "othala", "raido", "kaunan", "mannaz", "raido", "dagaz"],
  ["sowilo", "kaunan", "mannaz", "gebo", "ehwaz", "mannaz"],
  ["raido", "mannaz", "isa", "gebo", "algiz"],
]

const GREEN = "#57c48e"
const R_RUNES = 86 // radius of the rune band's centre line

function ringItems() {
  const glyphs = WORDS.reduce((n, w) => n + w.length + 2, 0)
  const step = 360 / glyphs
  const items: { kind: "rune" | "star"; name?: string; angle: number }[] = []
  let a = 0
  for (const word of WORDS) {
    for (const name of word) { items.push({ kind: "rune", name, angle: a }); a += step }
    a += step * 0.5
    items.push({ kind: "star", angle: a })
    a += step * 1.5
  }
  return items
}
const ITEMS = ringItems()

const pt = (r: number, deg: number) => {
  const t = ((deg - 90) * Math.PI) / 180
  return [r * Math.cos(t), r * Math.sin(t)]
}
const poly = (r: number, n: number, start: number) =>
  Array.from({ length: n }, (_, i) => pt(r, start + (360 / n) * i).map((v) => v.toFixed(2)).join(",")).join(" ")

function Star({ size = 4.2 }: { size?: number }) {
  const s = size, k = size * 0.22
  return <path d={`M0,${-s} L${k},${-k} L${s},0 L${k},${k} L0,${s} L${-k},${k} L${-s},0 L${-k},${-k} Z`} fill={GREEN} stroke="none" />
}

export function DoomSigil({ className }: { className?: string }) {
  return (
    <svg viewBox="-100 -100 200 200" className={className} aria-hidden="true"
         style={{ overflow: "visible", filter: `drop-shadow(0 0 3px ${GREEN}) drop-shadow(0 0 14px rgba(87,196,142,0.45))` }}>
      <g fill="none" stroke={GREEN} strokeLinecap="round" strokeLinejoin="round">
        {/* the outer ring: turns with the scroll */}
        <g style={{ transform: "rotate(calc(var(--sigil-spin, 0) * 1deg))" }}>
          <circle r={96} strokeWidth={0.9} />
          <circle r={76.5} strokeWidth={0.7} />
          {ITEMS.map((it, i) => (
            <g key={i} transform={`rotate(${it.angle.toFixed(2)}) translate(0 ${-R_RUNES})`}>
              {it.kind === "star" ? <Star /> : (
                <g transform="translate(-2.1 -3.5) scale(0.7)" strokeWidth={1.35}>
                  {RUNES[it.name!].map(([x1, y1, x2, y2], j) => <line key={j} x1={x1} y1={y1} x2={x2} y2={y2} />)}
                </g>
              )}
            </g>
          ))}
        </g>

        {/* the inner geometry: turns the other way, slower */}
        <g style={{ transform: "rotate(calc(var(--sigil-spin, 0) * -0.6deg))" }}>
          <circle r={71} strokeWidth={0.5} strokeDasharray="1.6 2.4" opacity={0.8} />
          <polygon points={poly(70, 3, 0)} strokeWidth={0.6} opacity={0.85} />
          <polygon points={poly(70, 3, 180)} strokeWidth={0.6} opacity={0.85} />
          <polygon points={poly(63, 4, 45)} strokeWidth={0.55} opacity={0.75} />
          <circle r={49} strokeWidth={0.8} />
          {/* small diamonds and ticks between the circles */}
          {Array.from({ length: 36 }, (_, i) => i * 10).filter((a) => a % 60 !== 0).map((a) => (
            <g key={a} transform={`rotate(${a}) translate(0 -64)`}>
              {a % 20 === 0
                ? <rect x={-1.3} y={-1.3} width={2.6} height={2.6} transform="rotate(45)" strokeWidth={0.5} />
                : <line x1={0} y1={-1.6} x2={0} y2={1.6} strokeWidth={0.5} />}
            </g>
          ))}
        </g>
      </g>
    </svg>
  )
}
