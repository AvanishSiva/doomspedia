/** The sigil, simplified to read at small sizes (the same drawing as public/favicon.svg, without its tile). */
export function SigilMark({ className }: { className?: string }) {
  return (
    <svg viewBox="-32 -32 64 64" className={className} aria-hidden="true">
      <g fill="none" stroke="currentColor" strokeLinejoin="round" strokeLinecap="round">
        <circle r="30" strokeWidth="2"/>
        <circle r="22" strokeWidth="1.6"/>
        <g strokeWidth="1.6"><line x1="9.18" y1="-22.72" x2="11.05" y2="-27.35"/><line x1="22.55" y1="-9.57" x2="27.15" y2="-11.53"/><line x1="22.72" y1="9.18" x2="27.35" y2="11.05"/><line x1="9.57" y1="22.55" x2="11.53" y2="27.15"/><line x1="-9.18" y1="22.72" x2="-11.05" y2="27.35"/><line x1="-22.55" y1="9.57" x2="-27.15" y2="11.53"/><line x1="-22.72" y1="-9.18" x2="-27.35" y2="-11.05"/><line x1="-9.57" y1="-22.55" x2="-11.53" y2="-27.15"/></g>
        <polygon points="0.00,-19.00 16.45,9.50 -16.45,9.50" strokeWidth="1.5"/>
        <polygon points="0.00,19.00 -16.45,-9.50 16.45,-9.50" strokeWidth="1.5"/>
        <polygon points="13.08,-13.08 13.08,13.08 -13.08,13.08 -13.08,-13.08" strokeWidth="1.4"/>
        <circle r="10" strokeWidth="1.6"/>
      </g>
      <g fill="currentColor"><circle cx="0.00" cy="-27.00" r="1.6"/><circle cx="19.09" cy="-19.09" r="1.6"/><circle cx="27.00" cy="0.00" r="1.6"/><circle cx="19.09" cy="19.09" r="1.6"/><circle cx="0.00" cy="27.00" r="1.6"/><circle cx="-19.09" cy="19.09" r="1.6"/><circle cx="-27.00" cy="0.00" r="1.6"/><circle cx="-19.09" cy="-19.09" r="1.6"/></g>
    </svg>
  )
}
