/** Dev only (?mock, ?mock=limit, ?mock=network, ?mock=error, ?mock=resting): canned answers, so the UI can be built without spending questions. */
import type { AskResult } from "./api"

const wait = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const t = setTimeout(resolve, ms)
    signal?.addEventListener("abort", () => { clearTimeout(t); reject(new DOMException("aborted", "AbortError")) })
  })

export async function mockAsk(question: string, mode: string, signal?: AbortSignal): Promise<AskResult> {
  await wait(mode === "fast" ? 300 : 2600, signal)
  if (mode === "limit" || mode === "network") {
    const reset = new Date(); reset.setUTCHours(24, 0, 0, 0)
    return { kind: "limited", resetAt: reset.toISOString(), scope: mode === "network" ? "network" : "device" }
  }
  if (mode === "error") return { kind: "error", message: "The archive couldn't answer that (HTTP 503). Try again in a minute." }
  return {
    kind: "ok",
    data: {
      answer:
        `Victor von Doom is the ruler of Latveria and one of the most brilliant minds in the multiverse [1]. ` +
        `He is set to face the Avengers in Avengers: Doomsday, which follows the incursions first seen in Multiverse of Madness [2].\n\n` +
        `The Fantastic Four: First Steps ends with a tease of him on Earth-828 [3]. (Mock answer for: "${question}")`,
      tool: "character_lookup",
      cached: mode === "cached",
      degraded: false,
      citations: [
        { n: 1, page_title: "Doctor Doom", source_url: "https://marvelcinematicuniverse.fandom.com/wiki/Doctor_Doom" },
        { n: 2, page_title: "Avengers: Doomsday", source_url: "https://marvelcinematicuniverse.fandom.com/wiki/Avengers:_Doomsday" },
        { n: 3, page_title: "The Fantastic Four: First Steps", source_url: "https://marvelcinematicuniverse.fandom.com/wiki/The_Fantastic_Four:_First_Steps" },
      ],
      chunks: mode === "cached" ? [] : [
        { n: 1, page_title: "Doctor Doom", section_heading: "Biography", score: 7.91, url: "https://marvelcinematicuniverse.fandom.com/wiki/Doctor_Doom",
          text: "Victor von Doom is the monarch of Latveria, a scientist and sorcerer who wears an iron mask. Mock passage text for building the UI." },
        { n: 2, page_title: "Avengers: Doomsday", section_heading: "Plot", score: 5.42, url: "https://marvelcinematicuniverse.fandom.com/wiki/Avengers:_Doomsday",
          text: "The Avengers, the Fantastic Four and the X-Men face Doctor Doom. Mock passage text." },
        { n: 3, page_title: "The Fantastic Four: First Steps", section_heading: "Post-credits scene", score: 2.08, url: null,
          text: "A cloaked figure appears in the Baxter Building. Mock passage text." },
        { n: 4, page_title: "Doctor Strange in the Multiverse of Madness", section_heading: "Incursions", score: -1.37, url: null,
          text: "An incursion happens when two universes collide. Mock passage text." },
      ],
      timings_ms: mode === "cached" ? { route: 0, retrieve: 0, generate: 0, total: 23 } : { route: 1180, retrieve: 940, generate: 3260, total: 5470 },
    },
  }
}
