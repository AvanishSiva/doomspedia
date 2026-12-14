import { InkwellScrollComic } from "@/components/ui/inkwell-scroll-comic"
import { AskSection } from "@/components/doom/AskSection"
import { SiteFooter } from "@/components/doom/SiteFooter"
import { DoomSigil } from "@/components/doom/DoomSigil"
import { CarriedSigil } from "@/components/doom/CarriedSigil"
import { ConsentBanner } from "./components/doom/ConsentBanner"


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
  hand: "/comic/inset-hand.webp",  // the fist, cropped from panel one
  boot: "/comic/inset-boot.webp",  // the armoured boot on the golden steps
}

// Module-level so the array keeps one identity: the comic re-runs its animation effect when `captions` changes.
const CAPTIONS = [
  "Hear me, you who call yourselves heroes. Doom has watched your triumphs from the ashes of other worlds.",
  "You struck down a Titan and named it justice. Doom names it theft.",
  "Every life you saved was paid for by a world you never saw. Doom has seen every one.",
  "Doom asks no forgiveness of Heaven. He seeks no permission from Hell.",
  "Once, for a single soul, Doom descended into the Inferno. Hell itself surrendered her. So will you.",
  "I have come to take the lives you have stolen.",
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
          outro={"DOOM IS HERE.\nARE YOU READY FOR DOOM?"}
          outroSub=""
          flood="#0d2a1e"
          sigil={<DoomSigil />}
          chainScroll
          cta={{ label: "Ask Doomspedia", href: "#ask" }}
          art={ART}
        />
        <CarriedSigil />
        <AskSection />
        {/* "Under the mask" (HowItWorks) is hidden for now: put <HowItWorks /> back here to show it */}
      </main>
      <SiteFooter />
      <ConsentBanner />
    </>
  )
}
