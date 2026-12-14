
const PIXEL_ID = import.meta.env.VITE_META_PIXEL_ID as string | undefined
const CONSENT_KEY = "doomspedia-meta-consent"

export type Consent = "granted" | "denied" | null
export type MetaFields = { event_id: string; fbp: string | null; fbc: string | null }

type Fbq = ((...args: unknown[]) => void) & {
  callMethod?: (...args: unknown[]) => void
  queue: unknown[][]
  push: Fbq
  loaded: boolean
  version: string
}

declare global {
  interface Window {
    fbq?: Fbq
    _fbq?: Fbq
  }
}

export const pixelConfigured = Boolean(PIXEL_ID)

export function getConsent(): Consent {
  try {
    const v = localStorage.getItem(CONSENT_KEY)
    return v === "granted" || v === "denied" ? v : null
  } catch {
    return null
  }
}

export function setConsent(value: "granted" | "denied", externalId?: string | null) {
  try {
    localStorage.setItem(CONSENT_KEY, value)
  } catch {
    // storage blocked: the choice lasts for this page only
  }
  if (value === "granted") loadPixel(externalId)
}

/** Forget the choice so the banner asks again. Reloads, so a loaded Pixel is gone too. */
export function resetConsent() {
  try {
    localStorage.removeItem(CONSENT_KEY)
  } catch {
    // nothing stored
  }
  // Withdrawing consent also removes the Meta cookies, on the site domain and the bare host.
  for (const name of ["_fbp", "_fbc"]) {
    document.cookie = `${name}=; Max-Age=0; path=/; domain=.${location.hostname}`
    document.cookie = `${name}=; Max-Age=0; path=/`
  }
  window.location.reload()
}

let loaded = false

export function loadPixel(externalId?: string | null) {
  if (loaded || !PIXEL_ID || getConsent() !== "granted") return
  loaded = true

  const fbq = ((...args: unknown[]) => {
    if (fbq.callMethod) fbq.callMethod(...args)
    else fbq.queue.push(args)
  }) as Fbq
  fbq.queue = []
  fbq.push = fbq
  fbq.loaded = true
  fbq.version = "2.0"
  window.fbq = fbq
  window._fbq = fbq

  const script = document.createElement("script")
  script.async = true
  script.src = "https://connect.facebook.net/en_US/fbevents.js"
  document.head.appendChild(script)

  fbq("init", PIXEL_ID, externalId ? { external_id: externalId } : {})
  fbq("track", "PageView")
}

function cookie(name: string): string | null {
  const part = document.cookie.split("; ").find((c) => c.startsWith(`${name}=`))
  return part ? decodeURIComponent(part.slice(name.length + 1)) : null
}


export function trackSearch(): MetaFields | null {
  if (!loaded || !window.fbq) return null
  const eventId = crypto.randomUUID()
  window.fbq("track", "Search", {}, { eventID: eventId })
  return { event_id: eventId, fbp: cookie("_fbp"), fbc: cookie("_fbc") }
}