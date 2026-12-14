import { ExternalLink } from "lucide-react"
import { SigilMark } from "./SigilMark"
import { pixelConfigured, resetConsent } from "@/lib/meta"

export function SiteFooter() {
  return (
    <footer className="border-t border-gunmetal bg-obsidian px-4 py-12 sm:px-6">
      <div className="mx-auto flex max-w-5xl flex-col gap-8 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex items-center gap-3">
          <SigilMark className="size-10 text-cloak-glow/45" />
          <div>
            <p className="font-royal text-lg font-bold tracking-[0.06em] text-[#eef2ef]">Doomspedia</p>
            <p className="text-xs text-steel-dim">An MCU question answerer with its sources.</p>
          </div>
        </div>
        <nav aria-label="Footer" className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
          <a href="#ask" className="text-steel hover:text-gold-bright">Ask</a>
          <a href="https://github.com/AvanishSiva/doomspedia" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-steel hover:text-gold-bright">
            Source on GitHub <ExternalLink className="size-3" />
          </a>
          {pixelConfigured && (
            <button type="button" onClick={resetConsent} className="text-steel hover:text-gold-bright">
              Cookie settings
            </button>
          )}
        </nav>
      </div>
      <div className="mx-auto mt-10 max-w-5xl border-t border-gunmetal pt-6 text-xs leading-6 text-steel-dim/80">
        <p>
          A fan project, not affiliated with or endorsed by Marvel or Disney. Answers come from the Marvel Cinematic
          Universe Wiki and Wikipedia, under CC BY-SA; each answer links its pages.
        </p>
        <p className="mt-1">
          Comic art: AI-generated panels (Kling AI, Gemini); the tapestry hall is a wallpaper by azureasuraz. The scroll comic is
          based on the Inkwell Scroll Comic component.
        </p>
      </div>
    </footer>
  )
}
