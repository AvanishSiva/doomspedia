import { useEffect, useState } from "react"
import { clientId } from "@/lib/api"
import { getConsent, loadPixel, pixelConfigured, setConsent } from "@/lib/meta"

export function ConsentBanner() {
  const [open, setOpen] = useState(() => pixelConfigured && getConsent() === null)

  useEffect(() => {
    if (getConsent() === "granted") loadPixel(clientId())
  }, [])

  if (!open) return null

  const choose = (value: "granted" | "denied") => {
    setConsent(value, clientId())
    setOpen(false)
  }

  return (
    <div
      role="dialog"
      aria-label="Cookie consent"
      className="fixed inset-x-3 bottom-3 z-50 mx-auto max-w-xl rounded-lg border border-gunmetal bg-crypt/95 p-4 text-sm text-steel shadow-lg backdrop-blur sm:inset-x-6"
    >
    <p>
        Can Doomspedia use a Meta cookie to count visits and questions asked? Your questions are never shared.
    </p>
    <details className="mt-2 text-xs text-steel-dim">
    <summary className="cursor-pointer">Details</summary>
    If you allow it, the Meta Pixel sets a cookie, and your browser and our server send Meta basic visit
    data, like your device and IP address. You can change your choice any time under Cookie settings
    in the footer.
    </details>
      <div className="mt-3 flex justify-end gap-2">
        <button type="button" onClick={() => choose("denied")}
          className="rounded-md border border-rivet px-3 py-1.5 text-steel hover:border-steel">
          No thanks
        </button>
        <button type="button" onClick={() => choose("granted")}
          className="rounded-md border border-rivet px-3 py-1.5 text-steel hover:border-steel">
          Allow
        </button>
      </div>
    </div>
  )
}