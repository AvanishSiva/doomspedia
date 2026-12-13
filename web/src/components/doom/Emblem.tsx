/** Doomspedia's crest: a hooded iron mask. Original geometric drawing, not taken from any artwork. */
export function Emblem({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" className={className} aria-hidden="true">
      <path d="M32 2C15 2 6 16 6 31v22l13 9h26l13-9V31C58 16 49 2 32 2z" fill="#1f5a40" />
      <path d="M32 2C15 2 6 16 6 31v22l13 9h26l13-9V31C58 16 49 2 32 2z" fill="none" stroke="#0d2a1e" strokeWidth="1.5" />
      <path d="M17 20h30v23l-7 9H24l-7-9z" fill="#b9c2c4" />
      <path d="M17 20h30v23l-7 9H24l-7-9z" fill="url(#emblem-sheen)" />
      <path d="M20 27h9l-1 4h-8zM44 27h-9l1 4h8z" fill="#060807" />
      <path d="M31 31h2v10h-2z" fill="#7f8a8c" />
      <path d="M25 44h14v1.6H25zM26 47h12v1.6H26z" fill="#060807" />
      <path d="M17 20h30v2H17z" fill="#c9a24a" />
      <defs>
        <linearGradient id="emblem-sheen" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#fff" stopOpacity="0.35" />
          <stop offset="0.5" stopColor="#fff" stopOpacity="0" />
        </linearGradient>
      </defs>
    </svg>
  )
}
