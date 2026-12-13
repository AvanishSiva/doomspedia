import { InkwellScrollComic } from "@/components/ui/inkwell-scroll-comic"
import { AskSection } from "@/components/doom/AskSection"
import { HowItWorks } from "@/components/doom/HowItWorks"
import { SiteFooter } from "@/components/doom/SiteFooter"

// Your images, in web/public/comic/. fx/fy is the point the camera keeps in view.
const ART = {
  walk: { src: "/comic/panel-walk.webp", w: 2000, h: 1334, fx: 0.55, fy: 0.62,
          label: "Panel one: Doctor Doom's armoured fist strikes a masked giant under a green sky" },
  face: { src: "/comic/panel-face.webp", w: 2000, h: 1130, fx: 0.52, fy: 0.38, whole: true,
          label: "Panel two: Doctor Doom in his green cloak, raising a crumbling skeleton" },
  steps: { src: "/comic/panel-steps.webp", w: 2400, h: 1350, fx: 0.5, fy: 0.62,
           label: "Panel three: Doctor Doom stands before a golden tapestry of a glowing globe, between two torches" },
  // the glowing globe on the tapestry: the camera pushes into it and the red flood grows from it
  disc: { x: 0.513, y: 0.515, r: 0.12 },
  // the tapestry's picture rises inside its fixed border as you scroll (pixel box 768-1650 x 98-1199 of 2400 x 1350),
  // and Doom is cut out so it rises behind him
  rise: { src: "/comic/steps-rise.webp", x: 768 / 2400, y: 98 / 1350, w: 882 / 2400, h: 1101 / 1350,
          clip: "polygon(2.7% 0, 96.3% 0, 100% 100%, 0 100%)" },
  front: "/comic/steps-front.webp",
}

// Module-level so the array keeps one identity: the comic re-runs its animation effect when `captions` changes.
const CAPTIONS = [
  "Chapter I. Twenty years of films, a multiverse of answers, and nowhere to look them up.",
  "So Doom takes the matter into his own gauntlet.",
  "Every film, every series, every character page, read in release order.",
  "This is Doomspedia. Ask it anything about the MCU, and it answers with its sources.",
  "Step by step: route the question, search the lore, check the order of events.",
  "Until the answer, with its citations, is all that remains.",
]

export default function App() {
  return (
    <>
      <a
        href="#ask"
        className="sr-only z-50 rounded-md bg-gold px-4 py-2 font-royal text-sm font-bold text-obsidian focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >
        Skip the comic
      </a>
      <main className="bg-obsidian">
        <InkwellScrollComic
          height="100svh"
          name="Doomspedia"
          captions={CAPTIONS}
          outro="Ask, and the archive answers."
          outroSub="Doomspedia · the MCU, with sources"
          flood="#0d2a1e"
          chainScroll
          cta={{ label: "Ask Doomspedia", href: "#ask" }}
          art={ART}
        />
        <AskSection />
        <HowItWorks />
      </main>
      <SiteFooter />
    </>
  )
}
